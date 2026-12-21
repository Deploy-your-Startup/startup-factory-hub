"""Translate v1 feature documents into a graph with pinned product policy."""

from copy import deepcopy
from itertools import pairwise
from pathlib import Path

import yaml

from windmill_factory.line import TERMINALS, validate_graph
from windmill_factory.project_graph import CAPABILITIES


BUILTIN = yaml.safe_load((Path(__file__).with_name("legacy-v1.yaml")).read_text())["workflow"]
SPECS = {item["role"]: item for item in BUILTIN["sequence"] + BUILTIN["side_stations"]}
DEFAULTS = {item["option"]: item["enabled"] for item in SPECS.values() if "option" in item}
OPTIONAL = {key for key, spec in SPECS.items() if "option" in spec}
RESERVED = set(CAPABILITIES) | TERMINALS | {"feedback", "failure", "specification_question"}


def choices(changes):
    if not isinstance(changes, dict) or set(changes) - DEFAULTS.keys():
        raise ValueError("Unknown line option. Human approval and checking are required.")
    if any(type(value) is not bool for value in changes.values()):
        raise ValueError("Line options must be true or false.")
    result = DEFAULTS | changes
    if any(not any(result[option] for option in group) for group in BUILTIN["option_groups"]):
        raise ValueError("At least one independent code review is required.")
    return result


def topology(template, options):
    """Instantiate options over the trusted ordered template in canonical role space."""
    configured = template["stations"]
    sequence = [item for item in BUILTIN["sequence"] if options.get(item.get("option"), True)]
    keys = [item["role"] for item in sequence]
    result = {}
    for number, item in enumerate(sequence + BUILTIN["side_stations"], 1):
        role = item["role"]
        station = deepcopy(configured.get(item.get("copy", role)))
        station["number"] = number
        if "label" in item:
            station["label"] = item["label"]
        variant = item.get("variant")
        if variant and options[variant["option"]]:
            station["label"] = variant["label"]
        advance = "approve" if station["kind"] == "human" else "pass"
        if role in keys and (index := keys.index(role)) + 1 < len(keys):
            station["next"][advance] = keys[index + 1]
        result[role] = station
    return result


def aliases(stations):
    """Only a named role can rename a built-in station; roles cannot be duplicated."""
    result = {}
    for key, station in stations.items():
        role = station.get("role", key)
        if role == "check" and key not in RESERVED:
            continue
        if (
            not isinstance(role, str)
            or role not in CAPABILITIES or role in result or (key in RESERVED and key != role)
        ):
            raise ValueError(f"{key}: Invalid or duplicate station role.")
        result[role] = key
    return result


def remap(stations, names):
    """Rename keys and edge targets together, retaining a role marker only when needed."""
    result = {}
    for key, previous in stations.items():
        station = deepcopy(previous)
        name = names.get(key, key)
        if name != key:
            role = station.get("role", key)
            if role == name:
                station.pop("role", None)
            else:
                station["role"] = role
        station["next"] = {outcome: names.get(target, target) if isinstance(target, str) else target for outcome, target in station["next"].items()}
        if name in result:
            raise ValueError(f"{name}: Station IDs must be unique.")
        result[name] = station
    return result


def canonical(stations):
    return remap(stations, {key: role for role, key in aliases(stations).items()})


def replace_aliases(document, requested):
    names = {aliases(document["stations"])[role]: key for role, key in requested.items()}
    document["stations"] = remap(document["stations"], names)
    document["start"] = names.get(document["start"], document["start"])


def retryable(outcome, target, station):
    return outcome != advance(station) and target in BUILTIN["retry_targets"]


def advance(station):
    return "approve" if station["kind"] == "human" else "pass"


def feature_checks(stations, expected):
    """Read extra checks from their execution order in canonical role space."""
    if not expected.keys() <= stations.keys():
        raise ValueError("Approval, checking and an independent review are required.")
    anchor = BUILTIN["checks_before"]
    predecessor = next(key for key, station in expected.items() if station["next"].get(advance(station)) == anchor)
    extras = stations.keys() - expected.keys()
    checks = {}
    key = stations[predecessor]["next"].get("pass")
    while isinstance(key, str) and key in extras - checks.keys():
        station = stations[key]
        if (
            station.get("role") != "check"
            or station.get("kind") != "script"
            or set(station["next"]) != {"pass", "failed"}
            or station["next"]["failed"] not in (BUILTIN["rework"], "stop")
            or not (station.get("checks") or station.get("inherit_checks") is True)
        ):
            raise ValueError(f"{key}: Additional checks need actions and valid transitions.")
        checks[key] = station
        key = station["next"]["pass"]
    if key != anchor or checks.keys() != extras:
        raise ValueError("Additional checks must come before the final check.")
    return checks


def install_checks(stations, checks):
    """Splice ordered extra checks immediately before the final check, keeping aliases."""
    names = aliases(stations)
    normal = canonical(stations)
    primary = BUILTIN["checks_before"]
    old_checks = {key for key, item in normal.items() if item.get("role") == "check"}
    predecessor = next(
        item for key, item in normal.items()
        if key not in old_checks and item["next"].get(advance(item)) in old_checks | {primary}
    )
    predecessor["next"][advance(predecessor)] = next(iter(checks), primary)
    additions = deepcopy(checks)
    for key, target in pairwise([*additions, primary]):
        additions[key]["next"]["pass"] = target
    ordered = {}
    for key, station in sorted(normal.items(), key=lambda item: item[1]["number"]):
        if key == primary:
            ordered.update(additions)
        if key not in old_checks:
            ordered[key] = station
    stations.clear()
    stations.update(remap(ordered, names))
    for number, station in enumerate(stations.values(), 1):
        station["number"] = number


def configure(base, changes, template):
    """Change the feature options while retaining reviewed IDs, settings and stop choices."""
    if base.get("explicit"):
        if changes != base.get("line"):
            raise ValueError("Edit the stations and routes in the project's factory.yaml.")
        return deepcopy(base)
    options = choices(changes)
    graph = topology(template, options)
    old = topology(template, choices(base.get("line", {})))
    original = base["stations"]
    names = aliases(original) | aliases(base.get("inactive_stations", {}))
    stations = canonical(original)
    install_checks(graph, feature_checks(stations, old))
    retained = canonical(base.get("inactive_stations", {}))
    for key, station in stations.items():
        if key not in graph and (station != old.get(key) or names.get(key) != key):
            retained[key] = deepcopy(station)
    for key, target in graph.items():
        previous = stations.get(key) or retained.pop(key, None)
        if not previous:
            continue
        if key == "result":
            target["kind"] = previous["kind"]
        for field, value in previous.items():
            if field in {"number", "kind", "next", "role"}:
                continue
            if field == "label" and value == old.get(key, {}).get("label"):
                continue
            target[field] = deepcopy(value)
        for outcome, destination in target["next"].copy().items():
            if previous["next"].get(outcome) == "stop" and retryable(outcome, destination, target):
                target["next"][outcome] = "stop"
    result = {**deepcopy(base), "line": options, "stations": remap(graph, names)}
    result.pop("inactive_stations", None)
    if retained:
        result["inactive_stations"] = remap(retained, names)
    return result


def resolve_feature(source, standard):
    """Attach capabilities and graph-wide requirements from the trusted feature template."""
    if source.get("explicit"):
        from .project_graph import compile_graph
        return compile_graph(source)
    graph = deepcopy(source)
    graph.pop("workflow", None)
    graph.update(engine=1, policy=BUILTIN["policy"], line_label=BUILTIN["line_label"])
    graph["limits"].update(BUILTIN["limits"])
    stations = graph["stations"]
    names = aliases(stations)
    handoff = names[BUILTIN["handoff"]]
    if graph.get("publish", {}).get("mode") == "none":
        graph["inactive_handoff"] = handoff
        del stations[handoff]
        for station in stations.values():
            for outcome, target in station["next"].items():
                if target == handoff:
                    station["next"][outcome] = "complete"
    specs = topology(standard, choices(graph.get("line", {})))
    retry_targets = {names[role]: quota for role, quota in BUILTIN["retry_targets"].items()}
    required = []
    for key, station in sorted(stations.items(), key=lambda item: item[1]["number"]):
        role = station.get("role", key)
        spec = SPECS.get(role, BUILTIN["added_check"])
        display = deepcopy(spec["display"])
        variant = spec.get("variant")
        if variant and graph.get("line", {}).get(variant["option"]):
            display.update(variant["display"])
        default = specs.get(role, {}).get("label")
        if station["label"] != default or "short" not in display:
            display["short"] = station["label"]
        success = advance(station)
        routes = station["next"]
        # Restart all mandatory checks after a review clarification, including custom checks.
        if spec["operation"] == "review_candidate":
            routes["questions"] = required[0]
        routes.setdefault(success, "complete")
        station.update(
            role=role, display=display, advance=success, operation=spec["operation"],
            requires_approval=role not in BUILTIN["approval_exempt"],
            retry={outcome: retry_targets[target] for outcome, target in routes.items()
                   if outcome != success and target in retry_targets} | {
                       outcome: quota for outcome, quota in spec.get("retry", {}).items() if outcome in routes
                   },
            outcomes=list(routes),
        )
        if role == BUILTIN["approval"]:
            station["grants_approval"] = True
        if "ask_human" in spec:
            station["ask_human"] = spec["ask_human"]
        if spec.get("required_pass"):
            required.append(key)
    graph["resume"] = {"implementation": names[BUILTIN["implementation"]], "verification": required[0]}
    graph["retry_counters"] = BUILTIN["retry_counters"]
    graph["retry_labels"] = BUILTIN["retry_labels"]
    graph["required_passes"] = required
    validate_graph(graph)
    if graph.get("integration_workflow"):
        from windmill_factory import integration_line

        integration_line.resolve(graph)
    return graph
