"""Resolve the startup's explicit interface and feature workflow from immutable Git blobs."""

import copy
import re
import yaml
import shlex
import subprocess
from pathlib import PurePosixPath

from windmill_factory import core, factory_config, line as layout, local_skills

INTERFACE = "startup-interface.yaml"
PLAYBOOK = "factory.yaml"
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
MAX_BYTES = 262144


def mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} muss eine Zuordnung sein.")
    return value


def file_path(name):
    if (
        not isinstance(name, str)
        or not name
        or PurePosixPath(name).is_absolute()
        or any(part in {"", ".", "..", ".git", ".factory"} for part in name.split("/"))
        or any(char in name for char in "\\:\n\r\0")
    ):
        raise ValueError("Erwartet wird ein relativer Dateipfad im Projekt.")
    return name


def read_blob(repo, sha, name, optional=False):
    file_path(name)
    entry = core.git(repo, "ls-tree", sha, "--", ":(literal)" + name)
    if optional and not entry:
        return None
    if not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError(f"{name} fehlt oder ist keine reguläre Datei am gewählten Git-Stand.")
    blob = entry.split()[2]
    if int(core.git(repo, "cat-file", "-s", blob)) > MAX_BYTES:
        raise ValueError(f"{name} ist größer als 256 KiB.")
    # Keep trailing whitespace in block scalars, including literal command arguments.
    return subprocess.check_output(["git", "-C", str(repo), "cat-file", "blob", blob]).decode("utf-8")


def document(raw, name, keys):
    value = mapping(factory_config.parse(raw), name)
    if type(value.get("version")) is not int or value["version"] != 1 or set(value) - keys - {"version"}:
        raise ValueError(f"{name} benötigt Version 1 und bekannte Felder.")
    return value


def interface(raw):
    value = document(raw, INTERFACE, {"actions", "resources"})
    actions = mapping(value.get("actions"), "actions")
    resources = mapping(value.get("resources", {}), "resources")
    if len(actions) + len(resources) > 100:
        raise ValueError("Die Schnittstelle ist auf 100 Einträge begrenzt.")
    for name, action in actions.items():
        mapping(action, name)
        argv = action.get("argv")
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"(?:setup|checks|scripts)\.[\w.-]+", name)
            or set(action) - {"argv", "report", "selectable"}
            or ("selectable" in action and (
                not name.startswith("checks.") or type(action["selectable"]) is not bool
            ))
            or not isinstance(argv, list)
            or not argv
            or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in argv)
        ):
            raise ValueError(
                f"{name} benötigt setup.*, scripts.* oder checks.* und eine argv-Liste aus Text."
            )
        if "report" in action:
            file_path(action["report"])
    for name, resource in resources.items():
        if (
            not isinstance(name, str)
            or not IDENTIFIER.fullmatch(name)
            or set(mapping(resource, name)) != {"path"}
        ):
            raise ValueError(f"Ungültige Ressource {name}.")
        file_path(resource["path"])
    return {"actions": actions, "resources": resources}


def additions(base):
    extra = mapping(base["interface_additions"], "interface_additions")
    if set(extra) - {"project_id", "actions", "resources"} or not isinstance(extra.get("project_id"), str):
        raise ValueError("Die Erweiterung der Schnittstelle braucht eine Projekt-ID.")
    data = interface(
        yaml.safe_dump(
            {"version": 1, "actions": extra.get("actions", {}), "resources": extra.get("resources", {})}
        )
    )
    if (
        any(not key.startswith(("scripts.", "checks.", "setup.")) for key in data["actions"])
        or "skills.grilling" in data["resources"]
    ):
        raise ValueError("Ungültige Schnittstellenerweiterung.")
    return data


GRILLING = """Challenge the planned feature before approval. Investigate facts in the repository first.
Identify unresolved product decisions and dependencies. For each independent open decision ask a
concrete German question with alternatives and a recommendation via status questions. Use prior answers,
revisit dependent decisions next round and never invent user consent. Once settled, evaluate the plan
against the answers and request revision if necessary. Preserve the station output format and approval."""


def merge_options(target, settings):
    # A token override must not silently remove an inherited cost ceiling.
    for key, value in settings.items():
        if key == "budget":
            value = target.get("budget", {}) | mapping(value, "budget")
        target[key] = value


def overlay(raw, base):
    """Allow named line choices and station settings, never arbitrary job types or grants."""
    flow = copy.deepcopy(base)
    if raw is not None:
        value = document(raw, PLAYBOOK, {"extends", "workflows"})
        lines = mapping(value.get("workflows"), "workflows")
        from .ideas import research_settings

        research_settings(value)
        if value.get("extends") != "hub" or "feature" not in lines or set(lines) - {"feature", "discovery"}:
            raise ValueError("factory.yaml benötigt extends: hub und workflows.feature.")
        line = mapping(lines["feature"], "feature")
        if set(line) - {"acceptance", "stations", "limits", "line", "publish"}:
            raise ValueError("Unbekannte Workflow-Einstellung in workflows.feature.")
        if "line" in line:
            template = factory_config.parse(core.CONFIG_PATH.read_text())
            options = flow.get("line", {}) | mapping(line["line"], "line")
            flow = layout.configure(flow, options, template)
        if "publish" in line:
            flow["publish"] = flow.get("publish", {}) | mapping(line["publish"], "publish")
        if "acceptance" in line:
            flow["acceptance"] = line["acceptance"]
        merge_options(flow["limits"], mapping(line.get("limits", {}), "limits"))
        for stage, patch in mapping(line.get("stations", {}), "stations").items():
            # Ten-station portfolios listed this notification even when it had no settings.
            if stage in {"feedback", "stop"} and patch == {}:
                continue
            patch = mapping(patch, stage)
            if stage not in flow["stations"]:
                if patch.get("role") != "check" or patch.get("kind") != "script":
                    raise ValueError(f"{stage} ist keine gültige zusätzliche Prüfung.")
                flow["stations"][stage] = {"role": "check", "kind": "script", "next": {}}
                patch = {key: value for key, value in patch.items() if key not in {"role", "kind"}}
            if set(patch) - factory_config.OPTIONS - {"on"}:
                raise ValueError(f"{stage} enthält unzulässige Einstellungen.")
            station = flow["stations"][stage]
            for outcome, edge in mapping(patch.get("on", {}), "on").items():
                if set(mapping(edge, outcome)) != {"to"}:
                    raise ValueError(f"{stage}: Übergang benötigt ein Ziel.")
                station["next"][outcome] = edge["to"]
            merge_options(station, {k: v for k, v in patch.items() if k != "on"})
        canonical = layout.topology(factory_config.parse(core.CONFIG_PATH.read_text()), layout.choices(flow.get("line", {})))
        extras = layout.feature_checks(flow["stations"], canonical)
        if extras:
            # Numbering follows the validated execution order, independent of YAML mapping order.
            layout.install_checks(canonical, extras)
            flow["stations"] = {
                key: {**flow["stations"][key], "number": station["number"]} for key, station in canonical.items()
            }
    return factory_config.validate_flow(flow)


def resolve(repo, sha, base, preview=None, portfolio=None):
    ref = sha
    if preview and not core.git(repo, "ls-tree", sha, "--", INTERFACE):
        # A local, explicitly pinned preview may only add the two contracts to this exact base.
        if not re.fullmatch("[0-9a-f]{40}", preview) or core.git(repo, "rev-parse", preview + "^") != sha:
            raise ValueError("Die Vorschau der Projektverträge passt nicht mehr zum Ausgangscommit.")
        changes = set(core.git(repo, "diff", "--name-status", sha, preview).splitlines())
        if changes != {"A\t" + INTERFACE, "A\t" + PLAYBOOK}:
            raise ValueError("Eine Vertragsvorschau darf nur die beiden YAML-Dateien hinzufügen.")
        ref = preview
    harness = interface(read_blob(repo, ref, INTERFACE))
    check_catalog = sorted(key for key in harness["actions"] if key.startswith("checks."))
    if "interface_additions" in base:
        for group, items in additions(base).items():
            for name, item in items.items():
                if name in harness[group] and item != harness[group][name]:
                    raise ValueError(f"{name} ist im Projekt bereits anders definiert.")
                harness[group][name] = item
        harness = interface(yaml.safe_dump({"version": 1, **harness}))
    defaults = factory_config.parse(core.CONFIG_PATH.read_text())
    # Only non-default line settings can override inherited values. Explicit startup
    # choices are authoritative even when a designer saved an older complete document.
    flow = overlay(portfolio, defaults)
    flow["publish"].update(
        {k: v for k, v in base.get("publish", {}).items() if v != defaults["publish"].get(k)}
    )
    flow = overlay(read_blob(repo, ref, PLAYBOOK, optional=True), flow)
    # Compare against the same graph so generated edges never overwrite a project route.
    if "line" in base:
        flow = layout.configure(flow, base["line"], defaults)
    flow.pop("inactive_stations", None)
    canonical = layout.topology(defaults, layout.choices(base.get("line", {})))
    for field in ("name", "acceptance", "project_access", "resources"):
        if field in base and base[field] != defaults.get(field):
            flow[field] = base[field]
    for key, limit in base["limits"].items():
        if limit != defaults["limits"].get(key) or (key == "rework" and "line" in base):
            merge_options(flow["limits"], {key: limit})
    base_checks = layout.feature_checks(base["stations"], canonical)
    effective_defaults = layout.topology(defaults, layout.choices(flow.get("line", {})))
    project_checks = layout.feature_checks(flow["stations"], effective_defaults)
    checks = base_checks | {key: item for key, item in project_checks.items() if key not in base_checks}
    layout.install_checks(flow["stations"], checks)
    for stage, station in base["stations"].items():
        if stage not in canonical or stage not in flow["stations"]:
            continue
        for key, val in station.items():
            if key == "number" or val == canonical[stage].get(key):
                continue
            if key == "next":
                for outcome, target in val.items():
                    # Additional check edges have already been merged and reattached.
                    if target not in base_checks and target != canonical[stage]["next"].get(outcome):
                        flow["stations"][stage]["next"][outcome] = target
            else:
                merge_options(flow["stations"][stage], {key: val})
    factory_config.validate_flow(flow)
    for resource in harness["resources"].values():
        if not read_blob(repo, sha, resource["path"]).strip():
            raise ValueError(f"{resource['path']} ist leer.")
    harness["skills"] = {}
    for stage, station in flow["stations"].items():
        for key in station.get("before", []) + station.get("after", []):
            if key not in harness["actions"]:
                raise ValueError(f"{stage}: fehlendes Skript {key}.")
        total = 0
        for key in station.get("skills", []):
            if key.startswith(local_skills.PREFIX):
                if key not in base["stations"].get(stage, {}).get("skills", []):
                    raise ValueError("Lokale Skills müssen im Hub an der Station ausgewählt werden.")
                total += len(local_skills.read(core.DATA, key))
                continue
            if key == "skills.grilling":
                body = GRILLING
            elif key in harness["resources"]:
                body = read_blob(repo, sha, harness["resources"][key]["path"])
            else:
                raise ValueError(f"{stage}: fehlender Skill {key}.")
            harness["skills"][key] = body
            total += len(body)
        if total > local_skills.LIMIT:
            raise ValueError(f"{stage}: Skills sind auf {local_skills.LIMIT} Zeichen begrenzt.")
        for key in station.get("inputs", []):
            if key not in harness["resources"]:
                raise ValueError(f"{stage} benötigt die fehlende Ressource {key}.")
    notes = flow["publish"]["notes_resource"]
    if notes:
        if notes not in harness["resources"]:
            raise ValueError("Fehlende Ressource für die PR-Beschreibung: " + notes)
        harness["delivery_notes"] = read_blob(repo, ref, harness["resources"][notes]["path"])
        if len(harness["delivery_notes"]) > 8000:
            raise ValueError("PR-Hinweise sind auf 8000 Zeichen begrenzt.")
    verify = flow["stations"]["verify"]
    verify.setdefault("checks", ["checks.test"])
    station_actions = {
        stage: station.get("setup", []) + station["checks"]
        for stage, station in flow["stations"].items() if "checks" in station
    }
    ids = list(dict.fromkeys(action for actions in station_actions.values() for action in actions))
    for stage, actions in station_actions.items():
        for key in actions:
            if key not in harness["actions"]:
                raise ValueError(f"{stage} benötigt die fehlende Aktion {key} in {INTERFACE}.")
    unused = [
        key for key, action in harness["actions"].items()
        if key.startswith("checks.") and key not in ids and not (key in check_catalog and action.get("selectable"))
    ]
    if unused:
        raise ValueError("Keiner Station zugewiesene Checks: " + ", ".join(unused))
    return layout.resolve_feature(flow, defaults), {
        **harness,
        "sha": ref,
        "base_sha": sha,
        "selected": station_actions["verify"],
        "station_commands": {
            stage: [shlex.join(harness["actions"][key]["argv"]) for key in selected]
            for stage, selected in station_actions.items()
        },
        "check_catalog": check_catalog,
        "inherited_checks": list(project_checks),
        **({"station_actions": station_actions} if len(station_actions) > 1 else {}),
        "commands": [shlex.join(harness["actions"][key]["argv"]) for key in ids],
    }



def snapshot(project, sha, base):
    if "interface_additions" in base and base["interface_additions"]["project_id"] != project["id"]:
        raise ValueError("Die Schnittstellenerweiterung gehört zu einem anderen Projekt.")
    portfolio = core.get("settings", "portfolio_workflow") or {}
    from windmill_factory import publication

    flow, harness = resolve(
        core.mirror(project), sha, base, project.get("contract_preview"), portfolio.get("content")
    )
    flow["publish"] = publication.options({"flow": flow}, project)
    return flow, harness


def validate_target(project, base):
    """Allow configuring unconnected projects, but validate any available contract before saving."""
    if project and (
        project.get("contract_preview")
        or core.git(core.mirror(project), "ls-tree", project["sha"], "--", INTERFACE)
    ):
        return snapshot(project, project["sha"], base)
    return layout.resolve_feature(base, factory_config.parse(core.CONFIG_PATH.read_text())), None


def describe(project, base):
    """Preview at the last fetched commit without a network request or executing project code."""
    try:
        flow, harness = snapshot(project, project["sha"], base)
        return {"effective": flow, "harness": harness}
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        return {"contract_error": str(error)}
