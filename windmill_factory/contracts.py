"""Resolve the startup's explicit interface and feature workflow from immutable Git blobs."""

import copy
import re
import shlex
import subprocess
from pathlib import PurePosixPath

from windmill_factory import core, factory_config, line as layout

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
            not re.fullmatch(r"(?:setup|checks)\.[\w.-]+", name)
            or set(action) - {"argv", "report"}
            or not isinstance(argv, list)
            or not argv
            or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in argv)
        ):
            raise ValueError(f"{name} benötigt setup.* oder checks.* und eine argv-Liste aus Text.")
        if "report" in action:
            file_path(action["report"])
    for name, resource in resources.items():
        if not IDENTIFIER.fullmatch(name) or set(mapping(resource, name)) != {"path"}:
            raise ValueError(f"Ungültige Ressource {name}.")
        file_path(resource["path"])
    return {"actions": actions, "resources": resources}


def overlay(raw, base):
    """Allow named line choices and station settings, never arbitrary job types or grants."""
    flow = copy.deepcopy(base)
    if raw is not None:
        value = document(raw, PLAYBOOK, {"extends", "workflows"})
        lines = mapping(value.get("workflows"), "workflows")
        if value.get("extends") != "hub" or set(lines) != {"feature"}:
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
        flow["limits"].update(mapping(line.get("limits", {}), "limits"))
        for stage, patch in mapping(line.get("stations", {}), "stations").items():
            # Ten-station portfolios listed this notification even when it had no settings.
            if stage == "feedback" and patch == {}:
                continue
            if stage not in flow["stations"] or set(mapping(patch, stage)) - factory_config.OPTIONS - {"on"}:
                raise ValueError(f"{stage} ist unbekannt oder enthält unzulässige Einstellungen.")
            station = flow["stations"][stage]
            for outcome, edge in mapping(patch.get("on", {}), "on").items():
                if set(mapping(edge, outcome)) != {"to"}:
                    raise ValueError(f"{stage}: Übergang benötigt ein Ziel.")
                station["next"][outcome] = edge["to"]
            station.update({k: v for k, v in patch.items() if k != "on"})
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
        if limit != defaults["limits"][key] or (key == "rework" and "line" in base):
            flow["limits"][key] = limit
    for stage, station in base["stations"].items():
        if stage not in flow["stations"]:
            continue
        for key, val in station.items():
            if val != canonical[stage].get(key):
                if key == "next":
                    for outcome, target in val.items():
                        if target != canonical[stage][key][outcome]:
                            flow["stations"][stage][key][outcome] = target
                else:
                    flow["stations"][stage][key] = val
    factory_config.validate_flow(flow)
    for resource in harness["resources"].values():
        if not read_blob(repo, sha, resource["path"]).strip():
            raise ValueError(f"{resource['path']} ist leer.")
    for stage, station in flow["stations"].items():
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
    if flow["publish"]["mode"] == "none":
        del flow["stations"]["result"]
        for station in flow["stations"].values():
            if station["next"].get("pass") == "result":
                del station["next"]["pass"]
    verify = flow["stations"]["verify"]
    verify.setdefault("checks", ["checks.test"])
    ids = verify.get("setup", []) + verify["checks"]
    for key in ids:
        if key not in harness["actions"]:
            raise ValueError(f"verify benötigt die fehlende Aktion {key} in {INTERFACE}.")
    unused = [k for k in harness["actions"] if k.startswith("checks.") and k not in ids]
    if unused:
        raise ValueError("Keiner Station zugewiesene Checks: " + ", ".join(unused))
    return flow, {
        **harness,
        "sha": ref,
        "base_sha": sha,
        "selected": ids,
        "commands": [shlex.join(harness["actions"][key]["argv"]) for key in ids],
    }


def snapshot(project, sha, base):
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
    return base, None


def describe(project, base):
    """Preview at the last fetched commit without a network request or executing project code."""
    try:
        flow, harness = snapshot(project, project["sha"], base)
        return {"effective": flow, "harness": harness}
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        return {"contract_error": str(error)}
