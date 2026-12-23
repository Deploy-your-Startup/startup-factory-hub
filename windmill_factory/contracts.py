"""Resolve the startup's explicit interface and feature workflow from immutable Git blobs."""

import copy
import re
import yaml
import shlex
import subprocess
from pathlib import PurePosixPath

from windmill_factory import core, factory_config, feature_layout as layout, local_skills, result_routes, tool_policy

INTERFACE = "factory-interface.yaml"
LEGACY_INTERFACE = "startup-interface.yaml"
PLAYBOOK = "factory.yaml"
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
MAX_BYTES = 262144


class MissingInheritedChecks(ValueError):
    def __init__(self, checks):
        self.checks = checks
        names = ", ".join(checks)
        super().__init__(f"{names}: The referenced check is missing in the project contract.")


def mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping.")
    return value


def file_path(name):
    if (
        not isinstance(name, str)
        or not name
        or PurePosixPath(name).is_absolute()
        or any(part in {"", ".", "..", ".git", ".factory"} for part in name.split("/"))
        or any(char in name for char in "\\:\n\r\0")
    ):
        raise ValueError("Expected a relative file path in the project.")
    return name


def interface_name(repo, sha):
    names = core.git(repo, "ls-tree", "--name-only", sha, "--", INTERFACE, LEGACY_INTERFACE).splitlines()
    if len(names) > 1:
        raise ValueError(f"Found two project contracts. Please use only {INTERFACE}.")
    return names[0] if names else INTERFACE


def read_blob(repo, sha, name, optional=False):
    if name == INTERFACE:
        name = interface_name(repo, sha)
    file_path(name)
    entry = core.git(repo, "ls-tree", sha, "--", ":(literal)" + name)
    if optional and not entry:
        return None
    if not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError(f"{name} is missing or is not a regular file at the selected Git revision.")
    blob = entry.split()[2]
    if int(core.git(repo, "cat-file", "-s", blob)) > MAX_BYTES:
        raise ValueError(f"{name} is larger than 256 KiB.")
    # Keep trailing whitespace in block scalars, including literal command arguments.
    return subprocess.check_output(["git", "-C", str(repo), "cat-file", "blob", blob]).decode("utf-8")


def document(raw, name, keys):
    value = mapping(factory_config.parse(raw), name)
    if type(value.get("version")) is not int or value["version"] != 1 or set(value) - keys - {"version"}:
        raise ValueError(f"{name} needs version 1 and known fields.")
    return value


def interface(raw):
    value = document(raw, INTERFACE, {"actions", "resources"})
    actions = mapping(value.get("actions"), "actions")
    resources = mapping(value.get("resources", {}), "resources")
    if len(actions) + len(resources) > 100:
        raise ValueError("The interface is limited to 100 entries.")
    for name, action in actions.items():
        mapping(action, name)
        argv = action.get("argv")
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"(?:setup|checks|scripts)\.[\w.-]+", name)
            or set(action) - {"argv", "report", "selectable", "evidence", "review_images", "tests"}
            or ("review_images" in action and (
                "evidence" not in action or type(action["review_images"]) is not bool
            ))
            or ("selectable" in action and (
                not name.startswith("checks.") or type(action["selectable"]) is not bool
            ))
            or not isinstance(argv, list)
            or not argv
            or not all(isinstance(arg, str) and arg and "\0" not in arg for arg in argv)
        ):
            raise ValueError(
                f"{name} needs setup.*, scripts.* or checks.* and an argv list of text."
            )
        if "evidence" in action:
            from . import visual_evidence

            if not name.startswith("checks."):
                raise ValueError("Image evidence needs a checks.* action.")
            if isinstance(action["evidence"], dict) and set(action["evidence"]) == {"ai"}:
                from . import visual_scenes

                visual_scenes.validate(action["evidence"]["ai"])
            else:
                visual_evidence.validate(action["evidence"])
            for pair in action["evidence"].get("screenshots", []):
                file_path(pair["before"])
                file_path(pair["after"])
        if "report" in action:
            file_path(action["report"])
        if "tests" in action:
            from . import scenario_tests

            if not name.startswith("checks.") or "report" not in action:
                raise ValueError(f"{name}: tests needs a checks.* action with a report.")
            scenario_tests.validate(action["tests"])
    for name, resource in resources.items():
        if (
            not isinstance(name, str)
            or not IDENTIFIER.fullmatch(name)
            or set(mapping(resource, name)) != {"path"}
        ):
            raise ValueError(f"Invalid resource {name}.")
        file_path(resource["path"])
    return {"actions": actions, "resources": resources}


def additions(base):
    extra = mapping(base["interface_additions"], "interface_additions")
    if set(extra) - {"project_id", "actions", "resources"} or not isinstance(extra.get("project_id"), str):
        raise ValueError("The interface extension needs a project ID.")
    data = interface(
        yaml.safe_dump(
            {"version": 1, "actions": extra.get("actions", {}), "resources": extra.get("resources", {})}
        )
    )
    if (
        any(not key.startswith(("scripts.", "checks.", "setup.")) for key in data["actions"])
        or "skills.grilling" in data["resources"]
    ):
        raise ValueError("Invalid interface extension.")
    return data


GRILLING = """Challenge the planned feature before approval. Investigate facts in the repository first.
Identify unresolved product decisions and dependencies. For each independent open decision ask a
concrete question in the language you use with the owner, with alternatives and a recommendation via status questions. Use prior answers,
revisit dependent decisions next round and never invent user consent. Once settled, evaluate the plan
against the answers and request revision if necessary. Preserve the station output format and approval."""


def merge_options(target, settings):
    # A token override must not silently remove an inherited cost ceiling.
    for key, value in settings.items():
        if key == "tool_policy":
            rules = tool_policy.combine(target.get(key, {}), value)
            if rules:
                target[key] = rules
            continue
        if key in ("budget", "order_budget", "daily_budget"):
            value = target.get(key, {}) | mapping(value, key)
        target[key] = value


def overlay(raw, base, workflow=None):
    """Allow named line choices and station settings, never arbitrary job types or grants."""
    flow = copy.deepcopy(base)
    if raw is not None:
        value = document(raw, PLAYBOOK, {"extends", "language", "workflows"})
        lines = mapping(value.get("workflows"), "workflows")
        from .ideas import research_settings

        research_settings(value)
        from . import blueprint

        if "extends" not in value:
            name, called = blueprint.select(lines, workflow)
            if "language" in value and value["language"] is None:
                raise ValueError(factory_config.LANGUAGE_ERROR)
            return blueprint.read(mapping(lines[name], name), called, name, value.get("language"))
        if "language" in value:
            raise ValueError("Replace the inherited workflow before setting a language in factory.yaml.")
        if value["extends"] == "hub" and workflow not in (None, blueprint.DEFAULT):
            raise ValueError("Replace the inherited workflow before adding more lines to factory.yaml.")
        if value["extends"] != "hub" or "feature" not in lines:
            raise ValueError("Declare a complete workflows.feature in factory.yaml.")
        line = mapping(lines["feature"], "feature")
        if set(line) - {"sandbox", "acceptance", "benchmark", "stations", "inactive_stations", "limits", "line", "publish"} - result_routes.KEYS:
            raise ValueError("Unknown workflow setting in workflows.feature.")
        workflows = {key: item for key, item in lines.items() if key not in {"feature", "discovery"}}
        if "line" in line:
            template = factory_config.parse(core.CONFIG_PATH.read_text())
            options = flow.get("line", {}) | mapping(line["line"], "line")
            flow = layout.configure(flow, options, template)
        if "publish" in line:
            flow["publish"] = flow.get("publish", {}) | mapping(line["publish"], "publish")
        if "sandbox" in line:
            from .sandbox import policy
            flow["sandbox"] = policy(flow.get("sandbox", {}), line["sandbox"])
        if "benchmark" in line:
            flow["benchmark"] = line["benchmark"]
        if "acceptance" in line:
            flow["acceptance"] = line["acceptance"]
        merge_options(flow["limits"], mapping(line.get("limits", {}), "limits"))
        patches = mapping(line.get("stations", {}), "stations")
        for key, patch in mapping(line.get("inactive_stations", {}), "inactive_stations").items():
            mapping(patch, key)
            if key in patches or key in flow["stations"]:
                raise ValueError(f"{key} cannot be active and inactive at the same time.")
        active = layout.aliases(flow["stations"])
        # Delivery operations need the verified commit. Compile their edges after the
        # handoff, outside the trusted approval, verification and review sequence.
        routes = {key: patch for key, patch in patches.items() if "uses" in mapping(patch, key)}
        if routes and result_routes.KEYS.intersection(line):
            raise ValueError("routing: Define transitions either on the stations or as a separate rule.")
        patches = {key: patch for key, patch in patches.items() if key not in routes}
        entry = None
        renames = {}
        for stage, patch in patches.items():
            if "role" not in patch or patch["role"] == "check":
                continue
            role = patch["role"]
            if not isinstance(role, str) or role not in active or role in renames:
                raise ValueError(f"{stage}: Unknown or duplicate role.")
            renames[role] = stage
        layout.replace_aliases(flow, renames)
        active = layout.aliases(flow["stations"])
        patched = set()
        for stage, patch in patches.items():
            # Older portfolios listed these notifications with no settings.
            if stage in {"feedback", "stop"} and patch == {}:
                continue
            stage = active.get(stage, stage)
            if stage in patched:
                raise ValueError(f"{stage}: Station options must be unique.")
            patched.add(stage)
            if stage not in flow["stations"]:
                if patch.get("role") != "check" or patch.get("kind") != "script":
                    raise ValueError(f"{stage} is not a valid additional check.")
                flow["stations"][stage] = {"role": "check", "kind": "script", "next": {}}
            station = flow["stations"][stage]
            if "role" in patch and patch["role"] != station.get("role", stage):
                raise ValueError(f"{stage}: The station role must not change.")
            if "kind" in patch and patch["kind"] != station["kind"]:
                raise ValueError(f"{stage}: The station type must not change.")
            if set(patch) - factory_config.OPTIONS - {"on", "role", "kind"}:
                raise ValueError(f"{stage} contains settings that are not allowed.")
            for outcome, edge in mapping(patch.get("on", {}), "on").items():
                target = result_routes.destination(edge, stage)
                if routes and stage == active[layout.BUILTIN["handoff"]] and outcome == "pass":
                    entry = target
                else:
                    station["next"][outcome] = active.get(target, target)
            # A new model without a provider follows the workspace default, even over a pinned parent.
            if "model" in patch and "provider_id" not in patch:
                station.pop("provider_id", None)
            merge_options(station, {k: v for k, v in patch.items() if k not in {"on", "role", "kind"}})
        choices = {"routing": {"start": entry, "stations": routes}} if routes else line
        result_routes.merge(flow, choices, workflows=workflows)
        expected = layout.topology(factory_config.parse(core.CONFIG_PATH.read_text()), layout.choices(flow.get("line", {})))
        extras = layout.feature_checks(layout.canonical(flow["stations"]), expected)
        if extras:
            # Numbering follows the validated execution order, independent of YAML mapping order.
            layout.install_checks(expected, extras)
            keys = [active.get(role, role) for role in expected]
            flow["stations"] = {
                key: {**flow["stations"][key], "number": number} for number, key in enumerate(keys, 1)
            }
    return factory_config.validate_flow(flow)


def scenarios_blocked(stations, actions):
    """Explain why this line cannot compare approved scenarios with executed tests."""
    roles = {node.get("role", name): node for name, node in stations.items()}
    files = roles.get("specify", {}).get("outputs", {}).values()
    if "approval" not in roles or not any(isinstance(kind, dict) for kind in files):
        return "require_scenarios needs an approved plan with declared files."
    verify = roles.get("verify", {})
    if not any("report" in actions.get(key, {}) for key in verify.get("setup", []) + verify.get("checks", [])):
        return "require_scenarios needs a check with a report."
    return None


def resolve(repo, sha, base, preview=None, portfolio=None, *, local_skill_grants=None, workflow=None):
    ref = sha
    if preview and not core.git(repo, "ls-tree", sha, "--", INTERFACE, LEGACY_INTERFACE):
        # A local, explicitly pinned preview may only add the two contracts to this exact base.
        if not re.fullmatch("[0-9a-f]{40}", preview) or core.git(repo, "rev-parse", preview + "^") != sha:
            raise ValueError("The project contract preview no longer matches the base commit.")
        changes = set(core.git(repo, "diff", "--name-status", sha, preview).splitlines())
        if changes != {"A\t" + interface_name(repo, preview), "A\t" + PLAYBOOK}:
            raise ValueError("A contract preview may only add the two YAML files.")
        ref = preview
    harness = interface(read_blob(repo, ref, INTERFACE))
    check_catalog = sorted(key for key in harness["actions"] if key.startswith("checks."))
    if "interface_additions" in base:
        for group, items in additions(base).items():
            for name, item in items.items():
                if name in harness[group] and item != harness[group][name]:
                    raise ValueError(f"{name} is already defined differently in the project.")
                harness[group][name] = item
        harness = interface(yaml.safe_dump({"version": 1, **harness}))
    defaults = factory_config.parse(core.CONFIG_PATH.read_text())
    raw = read_blob(repo, ref, PLAYBOOK)
    if base.get("explicit") or "extends" not in factory_config.parse(raw):
        # The designer also validates complete migration proposals against the current interface.
        flow = factory_config.validate_flow(copy.deepcopy(base)) if base.get("explicit") else overlay(raw, defaults, workflow)
        base_stations = flow["stations"]
        project_checks = {key: item for key, item in base_stations.items() if item.get("role") == "check"}
    else:
        # Only non-default line settings can override inherited values. Explicit startup
        # choices are authoritative even when a designer saved an older complete document.
        flow = overlay(portfolio, defaults)
        result_routes.merge(flow, base, hub=True)
        flow["publish"].update(
            {k: v for k, v in base.get("publish", {}).items() if v != defaults["publish"].get(k)}
        )
        flow = overlay(raw, flow)
        # Compare against the same graph so generated edges never overwrite a project route.
        if "line" in base:
            flow = layout.configure(flow, base["line"], defaults)
        flow.pop("inactive_stations", None)
        canonical = layout.topology(defaults, layout.choices(base.get("line", {})))
        for field in ("name", "acceptance", "project_access", "resources", "sandbox"):
            if field in base and base[field] != defaults.get(field):
                flow[field] = base[field]
        for key, limit in base["limits"].items():
            if limit != defaults["limits"].get(key) or (key == "rework" and "line" in base):
                merge_options(flow["limits"], {key: limit})
        base_stations = layout.canonical(base["stations"])
        project_names = layout.aliases(flow["stations"])
        hub_names = layout.aliases(base["stations"])
        flow["stations"] = layout.canonical(flow["stations"])
        flow["start"] = defaults["start"]
        base_checks = layout.feature_checks(base_stations, canonical)
        effective_defaults = layout.topology(defaults, layout.choices(flow.get("line", {})))
        project_checks = layout.feature_checks(flow["stations"], effective_defaults)
        missing = [key for key, station in base_checks.items() if station.get("inherit_checks") and key not in project_checks]
        if missing:
            raise MissingInheritedChecks(missing)
        checks = {}
        for key, station in base_checks.items():
            inherited = project_checks.get(key)
            if station.get("inherit_checks"):
                inherit_position = station.get("inherit_position")
                station = {field: value for field, value in station.items() if field not in {"inherit_checks", "inherit_position"}}
                station.update({field: inherited[field] for field in ("setup", "checks") if field in inherited})
                if inherit_position:
                    project_checks[key] = station
                    continue
            elif inherited and any(
                station.get(field, []) != inherited.get(field, []) for field in ("setup", "checks")
            ):
                raise ValueError(f"{key}: The check actions from the project contract remain required.")
            checks[key] = station
        checks.update({key: station for key, station in project_checks.items() if key not in checks})
        layout.install_checks(flow["stations"], checks)
        for stage, station in base_stations.items():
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
        names = {role: key for role, key in project_names.items() if key != role}
        names.update({role: key for role, key in hub_names.items() if key != role and role in project_names})
        layout.replace_aliases(flow, names)
        factory_config.validate_flow(flow)
    from .harness import tree

    for key, resource in harness["resources"].items():
        if key.startswith("skills.") and (package := tree(repo, sha, resource["path"])):
            if key == "skills.grilling" or key.startswith(local_skills.PREFIX):
                raise ValueError(f"Reserved skill ID: {key}")
            harness.setdefault("packages", {})[key] = package
            continue
        if not read_blob(repo, sha, resource["path"]).strip():
            raise ValueError(f"{resource['path']} is empty.")
    harness["skills"] = {}
    for stage, station in flow["stations"].items():
        if station.get("uses") == "action" and station["action"] not in harness["actions"]:
            raise ValueError(f"{stage}: Missing project action {station['action']}.")
        if validator := station.get("validate_outputs"):
            if set(harness["actions"].get(validator, {})) != {"argv"}:
                raise ValueError(f"{stage}: Missing or invalid output validator {validator}.")
        for key in station.get("before", []) + station.get("after", []):
            if key not in harness["actions"]:
                raise ValueError(f"{stage}: missing script {key}.")
        for key in station.get("tool_policy", {}):
            if key.startswith(("scripts.", "checks.")) and key not in station.get("tools", []):
                raise ValueError(f"{stage}: tool_policy refers to an unavailable action {key}.")
        for key in station.get("tools", []):
            if key not in harness["actions"]:
                raise ValueError(f"{stage}: missing tool {key}.")
        for key in station.get("available_skills", []):
            if key in station.get("skills", []) or key not in harness.get("packages", {}):
                raise ValueError(f"{stage}: {key} must be an optional project package.")
        total = 0
        for key in station.get("skills", []):
            if key in harness.get("packages", {}):
                continue
            if key.startswith(local_skills.PREFIX):
                identity = stage if flow.get("explicit") else station.get("role", stage)
                authorized = local_skill_grants if local_skill_grants is not None else base_stations.get(identity, {}).get("skills", [])
                if key not in authorized:
                    raise ValueError("Local skills must be selected on the station in the Hub.")
                total += len(local_skills.read(core.DATA, key))
                continue
            if key == "skills.grilling":
                body = GRILLING
            elif key in harness["resources"]:
                body = read_blob(repo, sha, harness["resources"][key]["path"])
            else:
                raise ValueError(f"{stage}: missing skill {key}.")
            harness["skills"][key] = body
            total += len(body)
        if total > local_skills.LIMIT:
            raise ValueError(f"{stage}: Skills are limited to {local_skills.LIMIT} characters.")
    from . import station_outputs
    station_outputs.resolve(flow["stations"], harness["resources"])
    routing = flow.get("routing") or {}
    for graph in [routing, *routing.get("workflows", {}).values()]:
        for node in graph.get("stations", {}).values():
            if node["uses"] == "action" and node["action"] not in harness["actions"]:
                raise ValueError("Missing release action: " + node["action"])
    preview_key = flow["publish"].get("preview_resource")
    if preview_key:
        from . import product_review
        if preview_key not in harness["resources"]:
            raise ValueError("Missing preview resource: " + preview_key)
        raw = read_blob(repo, ref, harness["resources"][preview_key]["path"])
        product_review.preview(raw, ref)
        harness["preview"] = raw
    notes = flow["publish"]["notes_resource"]
    if notes:
        if notes not in harness["resources"]:
            raise ValueError("Missing resource for the PR description: " + notes)
        harness["delivery_notes"] = read_blob(repo, ref, harness["resources"][notes]["path"])
        if len(harness["delivery_notes"]) > 8000:
            raise ValueError("PR notes are limited to 8000 characters.")
    primary_check = next((name for name, node in flow["stations"].items() if node.get("role", name) == "verify"), None)
    if not flow.get("explicit"):
        flow["stations"][primary_check].setdefault("checks", ["checks.test"])
    station_actions = {
        stage: station.get("setup", []) + station["checks"]
        for stage, station in flow["stations"].items() if "checks" in station
    }
    station_actions.update({key: [item["action"]] for key, item in flow["stations"].items()
                            if item.get("uses") == "action"})
    visual = [(stage, key) for stage, keys in station_actions.items() for key in keys
              if "evidence" in harness["actions"].get(key, {})]
    if len(visual) > 1 or (visual and visual[0][0] != primary_check):
        raise ValueError("Select exactly one image check in the final check station.")
    ids = list(dict.fromkeys(action for actions in station_actions.values() for action in actions))
    for stage, actions in station_actions.items():
        for key in actions:
            if key not in harness["actions"]:
                raise ValueError(f"{stage} needs the missing action {key} in {INTERFACE}.")
    if (flow["stations"].get(primary_check) or {}).get("require_scenarios"):
        if problem := scenarios_blocked(flow["stations"], harness["actions"]):
            raise ValueError(f"{primary_check}: {problem}")
    unused = [
        key for key, action in harness["actions"].items()
        if key.startswith("checks.") and key not in ids and not (key in check_catalog and action.get("selectable"))
    ]
    if unused and not flow.get("explicit"):
        raise ValueError("Checks not assigned to any station: " + ", ".join(unused))
    return layout.resolve_feature(flow, defaults), {
        **harness,
        "sha": ref,
        "base_sha": sha,
        "selected": station_actions.get(primary_check, []),
        "station_commands": {
            stage: [shlex.join(harness["actions"][key]["argv"]) for key in selected]
            for stage, selected in station_actions.items()
        },
        "check_catalog": check_catalog,
        "inherited_checks": list(project_checks),
        **({"station_actions": station_actions} if len(station_actions) > 1 or not primary_check else {}),
        "commands": [shlex.join(harness["actions"][key]["argv"]) for key in ids],
    }



def snapshot(project, sha, base):
    if "interface_additions" in base and base["interface_additions"]["project_id"] != project["id"]:
        raise ValueError("The interface extension belongs to another project.")
    from windmill_factory import publication

    # Existing startups own their workflow. Portfolio defaults are only copied during setup.
    portfolio = None

    flow, harness = resolve(
        core.mirror(project), sha, base, project.get("contract_preview"), portfolio,
        local_skill_grants=project.get("local_skill_grants", []) if project.get("source") else None,
    )
    flow["publish"] = publication.options({"flow": flow}, project)
    return flow, harness


def validate_target(project, base):
    """Allow configuring unconnected projects, but validate any available contract before saving."""
    if project and (
        project.get("contract_preview")
        or core.git(core.mirror(project), "ls-tree", project["sha"], "--", INTERFACE, LEGACY_INTERFACE)
    ):
        return snapshot(project, project["sha"], base)
    return layout.resolve_feature(base, factory_config.parse(core.CONFIG_PATH.read_text())), None


def describe(project, base):
    """Preview at the last fetched commit without a network request or executing project code."""
    try:
        flow, harness = snapshot(project, project["sha"], base)
        return {"effective": flow, "harness": harness}
    except MissingInheritedChecks as error:
        return {"contract_error": str(error), "stale_inherited_checks": error.checks}
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        return {"contract_error": str(error)}
