"""Validated edits of the supported Factory configuration; existing runs retain their snapshot."""

import hashlib
import json
import re
from copy import deepcopy

import yaml

from windmill_factory import core, feature_layout as layout, result_routes, tool_policy, write_policy


class Conflict(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    pass


# YAML 1.2 boolean spelling keeps "on" and "off" as literal strings.
UniqueLoader.yaml_implicit_resolvers = {
    key: [rule for rule in rules if rule[0] != "tag:yaml.org,2002:bool"]
    for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
UniqueLoader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(true|false)$"), list("tf"))


def unique_mapping(loader, node, deep=False):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if not isinstance(key, str) or key in result:
            raise ValueError("YAML keys must be unique.")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read(factory_id=None, workflow=None, *, mirrored=False):
    factory = core.get("factories", factory_id) if factory_id else None
    if factory_id and not factory:
        raise ValueError("Factory not found.")
    content = (
        factory["config"]
        if factory and factory.get("config") is not None
        else (core.get("settings", "factory_configuration") or {}).get(
            "content", core.CONFIG_PATH.read_text()
        )
    )
    from . import process_files

    versioned = process_files.read(factory_id, workflow, mirrored=mirrored)
    if versioned:
        content = versioned["content"]
    content = upgrade_document(content)
    # The same editor draft must never follow a reconnect to a different project or commit.
    scope = [content, versioned and versioned["sources"]]
    if factory:
        project = core.get("projects", factory.get("project_id")) or {}
        scope.extend(
            [
                factory_id,
                factory.get("project_id"),
                project.get("sha"),
                project.get("contract_preview"),
            ]
        )
    revision = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
    return {**(versioned or {}), "content": content, "revision": revision}


def upgrade_document(content):
    """Upgrade older editor documents for future attempts only."""
    document = parse(content)
    stations = document.get("stations", {})
    if document.get("explicit"):
        return content
    if stations.pop("stop", None) is not None:
        content = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
    if "feedback" in stations:
        template = parse(core.CONFIG_PATH.read_text())
        stations.pop("feedback")
        for key in ("specify", "plan_review", "result", "rework"):
            for group in (stations, document.get("inactive_stations", {})):
                if key not in group:
                    continue
                old = group[key]
                default = template["stations"][key]
                if key == "rework":
                    group[key] = {**default, "number": old["number"], "label": old["label"]}
                    if "inputs" in old:
                        group[key]["inputs"] = old["inputs"]
                    continue
                for event, target in list(old["next"].items()):
                    if target == "feedback":
                        del old["next"][event]
                        if event in default["next"]:
                            old["next"][event] = default["next"][event]
                if key == "specify":
                    for field in ("crew", "refinement", "draft_action"):
                        old.setdefault(field, default[field])
                if old["label"] in ("Result branch", "Stop in thread"):
                    old["label"] = default["label"]
        content = yaml.safe_dump(document, allow_unicode=True, sort_keys=False)
    return content


def parse(content):
    try:
        if any(isinstance(event, yaml.AliasEvent) for event in yaml.parse(content)):
            raise ValueError("The factory configuration does not support YAML aliases.")
        return yaml.load(content, Loader=UniqueLoader)
    except yaml.YAMLError:
        raise ValueError("Invalid YAML. Please check indentation and values.") from None


def editable_flow(document, project, stage=None):
    """Expose the active graph without copying unrelated project overrides into Hub settings."""
    from windmill_factory import contracts

    base = parse(document["content"])
    details = contracts.describe(project, base) if project else {}
    effective = details.get("effective", base)
    if stage is not None and stage not in effective["stations"]:
        raise ValueError("The station is not active in this line.")
    if base.get("explicit"):
        return base
    if effective.get("line") != base.get("line"):
        base = layout.configure(base, effective["line"], parse(core.CONFIG_PATH.read_text()))
        base["limits"]["rework"] = effective["limits"]["rework"]
    if stage is not None:
        template = parse(core.CONFIG_PATH.read_text())
        expected = layout.topology(template, layout.choices(base.get("line", {})))
        checks = layout.feature_checks(layout.canonical(base["stations"]), expected)
        resolved = effective["stations"][stage]
        if resolved.get("role") == "check" and stage not in checks:
            inherited = (details.get("harness") or {}).get("inherited_checks", [])
            canonical = layout.canonical(effective["stations"])[stage]
            checks[stage] = editable_station(canonical, inherited=stage in inherited)
            if stage in inherited:
                checks[stage]["inherit_position"] = True
            layout.install_checks(base["stations"], checks)
        base_names = layout.aliases(base["stations"])
        aliases = layout.aliases(effective["stations"])
        if handoff := effective.get("inactive_handoff"):
            aliases[layout.BUILTIN["handoff"]] = handoff
        layout.replace_aliases(base, {
            role: key for role, key in aliases.items()
            if role in base_names and key != base_names[role]
        })
    return base



def remove_missing_inherited_checks(base, missing):
    """Prepare an explicit repair without changing the saved configuration."""
    result = deepcopy(base)
    stations = result["stations"]
    expected = layout.topology(parse(core.CONFIG_PATH.read_text()), layout.choices(result.get("line", {})))
    checks = layout.feature_checks(layout.canonical(stations), expected)
    for key in missing:
        if checks[key].get("inherit_checks") is not True:
            raise ValueError(f"{key}: Not an inherited check station.")
        del checks[key]
    layout.install_checks(stations, checks)
    return result


def edit_checks(base, project, edits):
    """Update the check chain from ordered station IDs and project-declared actions."""
    from windmill_factory import contracts

    if base.get("explicit"):
        raise ValueError("Edit check stations and their routes in factory.yaml.")
    if not isinstance(edits, list) or len(edits) > 64:
        raise ValueError("The additional checks must be an ordered list.")
    try:
        effective, harness = contracts.validate_target(project, base)
    except contracts.MissingInheritedChecks as error:
        base = remove_missing_inherited_checks(base, error.checks)
        effective, harness = contracts.validate_target(project, base)
    if harness is None:
        raise ValueError("Connect a repository with approved check actions.")
    existing = {
        key: editable_station(station) for key, station in layout.canonical(effective["stations"]).items()
        if station.get("role") == "check"
    }
    inherited = set(harness["inherited_checks"])
    reserved = layout.RESERVED | set(base["stations"]) - existing.keys()
    base = deepcopy(base)
    stations = {}
    for entry in edits:
        if not isinstance(entry, dict) or set(entry) != {"id", "label", "checks"}:
            raise ValueError("An additional check needs an ID, a label and check actions.")
        key, label, checks = (entry[field] for field in ("id", "label", "checks"))
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key)
            or key.startswith("engine_")
            or key in reserved or key in stations
        ):
            raise ValueError(f"Invalid or duplicate check station: {key}")
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 100:
            raise ValueError(f"{key}: A short label is required.")
        if not isinstance(checks, list) or not checks or not all(isinstance(item, str) for item in checks):
            raise ValueError(f"{key}: Choose an approved check action.")
        prior = existing.get(key, {})
        if checks != prior.get("checks"):
            if key in inherited:
                raise ValueError(f"{key}: The check actions from the project contract remain required.")
            for action in checks:
                if action not in harness["check_catalog"]:
                    raise ValueError(f"{key}: {action} is not an approved check action from the project contract.")
        station = prior or {"role": "check", "kind": "script", "next": {"failed": layout.BUILTIN["rework"]}}
        stations[key] = {**station, "label": label.strip(), "checks": list(checks)}
        if key in inherited:
            stations[key] = editable_station(stations[key], inherited=True)
    if inherited - stations.keys():
        raise ValueError("Check stations from the project contract remain required.")
    # Keep only the overrides and the ordered prefix needed to reproduce the editor's route.
    # The rest still belongs to the project, even when it appeared in the submitted list.
    project_order = {key: position for position, key in enumerate(harness["inherited_checks"])}
    suffix_position = len(project_order)
    for key in reversed(list(stations)):
        if (
            key not in inherited or key in base["stations"] or stations[key]["label"] != existing[key]["label"]
            or project_order[key] >= suffix_position
        ):
            break
        suffix_position = project_order[key]
        del stations[key]
    layout.install_checks(base["stations"], stations)
    return validate_flow(base)

def editable_station(station, key=None, graph=None, *, inherited=False):
    result = {
        key: value for key, value in deepcopy(station).items()
        if key not in {"display", "advance", "requires_approval", "grants_approval", "operation", "retry", "outcomes", "ask_human"}
    }
    if inherited:
        result.pop("setup", None)
        result.pop("checks", None)
        result["inherit_checks"] = True
    if result.get("role") != "check" and key in (None, result.get("role")):
        result.pop("role", None)
    if graph and graph.get("explicit"):
        return result
    if station.get("operation") == "review_candidate":
        result["next"].pop("questions", None)
    if result["next"].get("pass") == "complete":
        if station.get("role") == "result":
            del result["next"]["pass"]
        else:
            result["next"]["pass"] = (graph or {}).get("inactive_handoff", layout.BUILTIN["handoff"])
    return result


OPTIONS = {
    "sandbox",
    "require_scenarios",
    "harness",
    "runner",
    "provider_id",
    "model",
    "effort",
    "budget",
    "skills",
    "available_skills",
    "tools",
    "tool_policy",
    "before",
    "after",
    "crew",
    "refinement",
    "draft_action",
    "wait_seconds",
    "label",
    "instructions",
    "agent_turns",
    "step_seconds",
    "inputs",
    "outputs",
    "validate_outputs",
    "checks",
    "setup",
    "acceptance",
}


def validate(content):
    return validate_flow(parse(content))


LANGUAGE = re.compile(r"[A-Za-z][A-Za-z ()-]{1,38}[A-Za-z)]")
LANGUAGE_ERROR = "language needs a language name in English, for example German or Swiss German."


def validate_flow(value):
    if (
        not isinstance(value, dict)
        or set(value)
        - {
            "version",
            "explicit",
            "workflow_id",
            "language",
            "name",
            "start",
            "limits",
            "sandbox",
            "stations",
            "project_access",
            "resources",
            "acceptance",
            "benchmark",
            "publish",
            "line",
            "inactive_stations",
            "interface_additions",
            "workflow",
            "workflows",
            "experiment_handoff",
            "integration_workflow",
            *result_routes.KEYS,
        }
        or not {"version", "name", "start", "limits", "stations"} <= set(value)
    ):
        raise ValueError("version, name, start, limits and stations must be kept.")
    if type(value["version"]) is not int or value["version"] != 1:
        raise ValueError("The line needs version 1 and starts with the specification.")
    if "benchmark" in value:
        from . import benchmarks
        benchmarks.validate(value["benchmark"])
    # Designer serialization must retain explicit opt-outs from portfolio routing.
    result_routes.merge(value, value, hub=True, keep_opt_out=True)
    if result_routes.configured(value) and isinstance(value.get("publish"), dict) and value["publish"].get("mode") == "none":
        raise ValueError("routing or release_check needs an active handoff.")
    if "workflow" in value and value["workflow"] != layout.BUILTIN:
        raise ValueError("The binding feature template cannot be changed here. Change the station name through the station’s label field in the startup.")
    if not isinstance(value["name"], str) or not 1 <= len(value["name"].strip()) <= 100:
        raise ValueError("The name must have between 1 and 100 characters.")
    if "resources" in value:
        if value["resources"] is None:
            raise ValueError("resources must contain memory_mb and tmp_mb.")
        core.runner_resources(value["resources"])
    write_policy.validate(value.get("project_access", {}))
    for project_id in value.get("project_access", {}):
        if not core.get("projects", project_id):
            raise ValueError("Unknown project in project_access: " + project_id)
    if "language" in value and not value.get("explicit"):
        raise ValueError("Replace the inherited workflow before setting a language in factory.yaml.")
    if "language" in value and (not isinstance(value["language"], str) or not LANGUAGE.fullmatch(value["language"])):
        raise ValueError(LANGUAGE_ERROR)
    if value.get("acceptance", "plan") not in ("plan", "local"):
        raise ValueError("acceptance must be plan or local.")
    if "publish" in value:
        from windmill_factory import publication

        publication.validate(value["publish"])
    if "interface_additions" in value:
        from windmill_factory import contracts

        contracts.additions(value)
    limits = value["limits"]
    ranges = {
        "plan_revisions": (1, 10),
        "rework": (0, 10),
        "agent_turns": (1, 100),
        "step_seconds": (30, 3600),
    }
    from windmill_factory import budgets

    if not isinstance(limits, dict) or set(limits) - {"budget"} - budgets.SETTINGS != set(ranges):
        raise ValueError("The four execution limits must be kept.")
    budgets.validate(limits.get("budget", {}))
    budgets.validate_shared(limits)
    for key, (low, high) in ranges.items():
        if type(limits[key]) is not int or not low <= limits[key] <= high:
            raise ValueError(f"{key} must be a whole number between {low} and {high} sein.")
    if "explicit" in value and value["explicit"] is not True:
        raise ValueError("Invalid explicit graph marker.")
    explicit = value.get("explicit")
    if "workflow_id" in value:
        from . import blueprint

        name = value["workflow_id"]
        if not explicit or not isinstance(name, str) or not blueprint.IDENTIFIER.fullmatch(name) or name == blueprint.DEFAULT:
            raise ValueError("Invalid line name in workflow_id.")
    if not explicit:
        baseline = parse(core.CONFIG_PATH.read_text())
        expected = layout.topology(baseline, layout.choices(value.get("line", {})))
    inactive = value.get("inactive_stations", {})
    if not isinstance(inactive, dict):
        raise ValueError("Only disabled stations can be kept for later.")
    stations = value["stations"]
    if not isinstance(stations, dict) or len(stations) > 64 or any(
        not isinstance(station, dict) or not isinstance(station.get("next"), dict)
        for station in stations.values()
    ):
        raise ValueError("The line needs valid stations and transitions.")
    from . import project_graph, station_outputs

    names = project_graph.bindings(stations) if explicit else layout.aliases(stations)
    station_outputs.validate(stations)
    if value.get("routing") and value["routing"]["stations"].keys() & (layout.RESERVED | stations.keys()):
        raise ValueError("routing: Station IDs must be unique across the entire line.")
    if not explicit and value["start"] != names.get(baseline["start"]):
        raise ValueError("The line starts with the specification.")
    if any(not isinstance(item, dict) for item in inactive.values()) or (
        layout.aliases(inactive).keys() - (layout.OPTIONAL - names.keys())
    ) or inactive.keys() & stations.keys():
        raise ValueError("Only disabled stations can be kept for later.")
    if explicit:
        if not isinstance(value.get("publish"), dict) or not {"mode", "automatic", "draft", "target"} <= value["publish"].keys():
            raise ValueError("Explicit lines require publication settings.")
        value["line"] = project_graph.options(names)
        project_graph.compile_graph(value)
    if not explicit:
        stations = layout.canonical(stations)
    extra = ({k: n for k, n in stations.items() if n.get("role") == "check"} if explicit
             else layout.feature_checks(stations, expected))
    for key in value["stations"] | inactive:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key) or key.startswith("engine_"):
            raise ValueError(f"Invalid ID for an additional station: {key}")
    if not explicit:
        layout.install_checks(expected, extra)
    for key, station in stations.items():
        role = station.get("role", key)
        if role == "result" and station.get("kind") == "agent" and value.get("explicit"):
            if value.get("publish", {}).get("mode") != "pull_request":
                raise ValueError("The publication agent needs pull_request mode.")
            if any(station.get(field) for field in ("tools", "skills", "available_skills", "before", "after")):
                raise ValueError("Publication is read-only. Only declared project inputs are allowed.")
        if not isinstance(station, dict) or set(station) - OPTIONS - {
            "number",
            "inherit_checks",
            "inherit_position",
            "role",
            *({"retry_limits", "uses", "action"} if explicit else set()),
            "kind",
            "next",
            "label",
            "instructions",
            "effort",
            "provider_id",
            "model",
            "resources",
        }:
            raise ValueError(
                f"{key}: Supported fields are label, instructions, resources and the model choice, plus the existing flow settings."
            )
        if "inherit_checks" in station and (
            key not in extra or station["inherit_checks"] is not True or {"checks", "setup"} & station.keys()
        ):
            raise ValueError(f"{key}: An inherited check takes its actions from the project contract.")
        if "inherit_position" in station and (station["inherit_position"] is not True or not station.get("inherit_checks")):
            raise ValueError(f"{key}: Only an inherited check can take its position from the project contract.")
        if not explicit and station.get("role") != ("check" if key in extra else None):
            raise ValueError(f"{key}: Invalid station role.")
        if not explicit:
            old = expected[key]
            allowed_routes = [old["next"]]
            allowed_routes.extend(
                {**old["next"], outcome: "stop"} for outcome, target in old["next"].items()
                if layout.retryable(outcome, target, old)
            )
            if station.get("next") not in allowed_routes or any(
                type(station.get(field)) is not type(old[field]) or station.get(field) != old[field]
                for field in ("number", "kind")
            ):
                raise ValueError(
                    f"{key}: Number, job type or transition does not fit the line. Approval and reviews must not be bypassed."
                )
        if not isinstance(station.get("label"), str) or not 1 <= len(station["label"].strip()) <= 100:
            raise ValueError(f"{key}: A short label is required.")
        from windmill_factory.sandbox import policy

        if "sandbox" in station and station["kind"] == "human":
            raise ValueError("Human decisions do not run sandbox commands.")
        policy(value.get("sandbox", {}), station.get("sandbox", {}))
        from windmill_factory import agent_session

        try:
            agent_session.validate({**station, "role": role}, value)
        except ValueError as error:
            raise ValueError(f"{key}: {error}") from None
        if "wait_seconds" in station and (
            station["kind"] != "human"
            or type(station["wait_seconds"]) is not int
            or not 60 <= station["wait_seconds"] <= 2592000
        ):
            raise ValueError(f"{key}: wait_seconds is allowed for the approval only, from 60 to 2592000.")
        if "tool_policy" in station:
            if station["kind"] != "agent":
                raise ValueError("tool_policy applies to agent stations only.")
            tool_policy.validate(station["tool_policy"])
        if "budget" in station:
            if station["kind"] != "agent":
                raise ValueError("Station budgets apply to AI stations only.")
            budgets.validate(station["budget"])
        for field in ("step_seconds", "agent_turns"):
            if field in station:
                low, high = ranges[field]
                if (field == "agent_turns" and station["kind"] != "agent") or (
                    type(station[field]) is not int or not low <= station[field] <= high
                ):
                    raise ValueError(f"{key}: Invalid limit {field}.")
        if "acceptance" in station and (
            station["kind"] != "agent" or station["acceptance"] not in ("plan", "local")
        ):
            raise ValueError(f"{key}: Invalid acceptance rule.")
        for field in ("skills", "available_skills", "tools", "before", "after"):
            prefixes = {"skills": "skills.", "available_skills": "skills.", "tools": ("scripts.", "checks.")}
            if field not in station:
                continue
            items = station[field]
            if (
                station["kind"] != "agent"
                or not isinstance(items, list)
                or len(items) > 12
                or not all(
                    isinstance(item, str) and item.startswith(prefixes.get(field, "scripts."))
                    for item in items
                )
                or len(set(items)) != len(items)
            ):
                raise ValueError(f"{key}: {field} needs unique IDs on an agent station.")
            if "skills.grilling" in items and role not in ("specify", "plan_review"):
                raise ValueError("Grill me needs a planning station that can ask questions.")
        if "require_scenarios" in station and (role != "verify" or type(station["require_scenarios"]) is not bool):
            raise ValueError(f"{key}: require_scenarios needs the final check station and true or false.")
        for field in ("setup", "checks", "inputs"):
            if field not in station:
                continue
            ids = station[field]
            if (
                (field != "inputs" and role not in ("verify", "check"))
                or (field == "inputs" and station["kind"] != "agent" and role not in {"rework", "verify", "approval", "check", "relay", "action"})
                or not isinstance(ids, list)
                or (field == "checks" and not ids)
                or not all(
                    isinstance(item, str) and item and (field == "inputs" or item.startswith(field + "."))
                    for item in ids
                )
                or len(set(ids)) != len(ids)
            ):
                raise ValueError(f"{key}: Invalid mapping for {field}.")
        if "effort" in station:
            from windmill_factory import model_registry

            if station["kind"] != "agent":
                raise ValueError("Thinking is available for AI stations only.")
            model_registry.validate_effort(station["effort"])
        if "provider_id" in station or "model" in station:
            from windmill_factory import model_registry

            if (
                station["kind"] != "agent"
                or ("provider_id" in station and not isinstance(station["provider_id"], str))
                or not isinstance(station.get("model"), str)
                or not 1 <= len(station["model"].strip()) <= 200
            ):
                raise ValueError(f"{key}: Only AI stations can select a model, with an optional provider.")
            if "provider_id" in station:
                model_registry.require(station["provider_id"])
        if "resources" in station:
            if station["kind"] == "human" or station["resources"] is None:
                raise ValueError(f"{key}: Resources are allowed for AI and script jobs only.")
            core.runner_resources(station["resources"])
        if "draft_action" in station:
            action = station["draft_action"]
            if (
                role != "specify"
                or not isinstance(action, str)
                or len(action) > 80
                or action != action.strip()
            ):
                raise ValueError("draft_action is a short text for the brief.")
        if "crew" in station or "refinement" in station:
            refinement = station.get("refinement")
            if (
                role != "specify"
                or station.get("crew") not in ("ai", "pair")
                or not isinstance(refinement, str)
                or not 1 <= len(refinement.strip()) <= 8000
            ):
                raise ValueError("Only the brief supports crew (pair or ai) and refinement as text.")
        instructions = station.get("instructions", "")
        if not isinstance(instructions, str) or len(instructions) > 8000:
            raise ValueError(f"{key}: instructions must be text of at most 8000 characters.")
        if instructions and station["kind"] != "agent":
            raise ValueError(f"{key}: Additional agent instructions are possible on AI stations only.")
    if inactive:
        # Validate parked settings too. Their edges are regenerated on reactivation.
        for key, prior in inactive.items():
            if not isinstance(prior, dict) or not isinstance(prior.get("next"), dict):
                raise ValueError(f"{key}: Invalid saved station.")
        if explicit:
            raise ValueError("Keep only active stations in an explicit line.")
        check = layout.configure(value, dict.fromkeys(layout.DEFAULTS, True), baseline)
        validate_flow(check)
    return value


def save(content, revision, factory_id=None, process_scope="startup", process_digest=None):
    from . import process_files

    with core.LOCK:
        workflow = parse(content).get("workflow_id")
        current = read(factory_id, workflow)
        if current["revision"] != revision:
            raise Conflict("The factory has changed in the meantime. Please review the proposal again.")
        proposal = process_files.prepare(factory_id, content, process_scope)
        if proposal["digest"] != process_digest:
            raise Conflict("The file change has changed. Please review and approve it again.")
        sha = process_files.apply(factory_id, proposal)
        return {**read(factory_id, workflow), "commit": sha, "process_change": proposal}
