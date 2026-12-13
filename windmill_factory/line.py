"""Resolve feature defaults and validate data-driven station graphs."""

import re
from copy import deepcopy

DEFAULTS = {"plan_review": True, "split_build": False, "review": True, "second_review": False}
OPTIONAL = {"plan_review", "frontend", "review", "second_review"}
RETRY_OUTCOMES = {"plan_review": "revise", "review": "revise", "second_review": "revise", "verify": "failed"}


def choices(changes):
    if not isinstance(changes, dict) or set(changes) - DEFAULTS.keys():
        raise ValueError("Unbekannte Linienoption. Die menschliche Freigabe und Prüfung sind Pflicht.")
    if any(type(value) is not bool for value in changes.values()):
        raise ValueError("Linienoptionen müssen true oder false sein.")
    result = DEFAULTS | changes
    if not (result["review"] or result["second_review"]):
        raise ValueError("Mindestens ein unabhängiges Code-Review ist erforderlich.")
    return result


def topology(template, options):
    """Derive both the canonical edges and the numbers. No user-provided job names or scripts."""
    stations = deepcopy(template["stations"])
    if not options["plan_review"]:
        del stations["plan_review"]
        stations["specify"]["next"]["pass"] = "approval"
    if options["split_build"]:
        stations["frontend"] = {**deepcopy(stations["implement"]), "label": "Frontend umsetzen"}
        stations["implement"]["label"] = "Backend umsetzen"
        stations["implement"]["next"]["pass"] = "frontend"
    if options["second_review"]:
        stations["second_review"] = {**deepcopy(stations["review"]), "label": "Zweite Meinung"}
        stations["review"]["next"]["pass"] = "second_review"
    if not options["review"]:
        del stations["review"]
        stations["verify"]["next"]["pass"] = "second_review"
    order = (
        "specify",
        "plan_review",
        "approval",
        "implement",
        "frontend",
        "verify",
        "review",
        "second_review",
        "result",
        "rework",
    )
    ordered = {}
    for key in order:
        if key in stations:
            ordered[key] = {**stations[key], "number": len(ordered) + 1}
    return ordered


def configure(base, changes, template):
    """Rewire only validated transitions. Retain station edits across disable/enable cycles."""
    options = choices(changes)
    graph = topology(template, options)
    old = topology(template, choices(base.get("line", {})))
    install_checks(graph, feature_checks(base["stations"], old))
    retained = deepcopy(base.get("inactive_stations", {}))
    for key, station in base["stations"].items():
        if key not in graph and station != old.get(key):
            retained[key] = deepcopy(station)
    for key, target in graph.items():
        previous = base["stations"].get(key) or retained.pop(key, None)
        if not previous:
            continue
        for field, value in previous.items():
            if field in {"number", "kind", "next", "role"}:
                continue
            if key == "implement" and field == "label" and value == old[key]["label"]:
                continue
            target[field] = deepcopy(value)
        outcome = RETRY_OUTCOMES.get(key)
        if outcome and previous["next"].get(outcome) == "stop":
            target["next"][outcome] = "stop"
    result = {**deepcopy(base), "line": options, "stations": graph}
    result.pop("inactive_stations", None)
    if retained:
        result["inactive_stations"] = retained
    return result


def feature_checks(stations, expected):
    """The feature policy allows checks between the last builder and final verification."""
    if not expected.keys() <= stations.keys():
        raise ValueError("Freigabe, Prüfung und unabhängiges Review sind Pflicht.")
    builder = "frontend" if "frontend" in expected else "implement"
    extras = stations.keys() - expected.keys()
    checks = {}
    key = stations[builder]["next"].get("pass")
    while isinstance(key, str) and key in extras - checks.keys():
        station = stations[key]
        if (
            station.get("role") != "check"
            or station.get("kind") != "script"
            or set(station["next"]) != {"pass", "failed"}
            or station["next"]["failed"] not in ("rework", "stop")
            or not station.get("checks")
        ):
            raise ValueError(f"{key}: Zusätzliche Prüfungen brauchen Aktionen und gültige Übergänge.")
        checks[key] = station
        key = station["next"]["pass"]
    if key != "verify" or checks.keys() != extras:
        raise ValueError("Zusätzliche Prüfungen müssen vor der abschließenden Prüfung liegen.")
    return checks


def install_checks(stations, checks):
    if not checks and not any(station.get("role") == "check" for station in stations.values()):
        return
    builder = "frontend" if "frontend" in stations else "implement"
    stations[builder]["next"]["pass"] = next(iter(checks), "verify")
    checks = deepcopy(checks)
    for key, target in zip(checks, [*checks.keys()][1:] + ["verify"], strict=True):
        checks[key]["next"]["pass"] = target
    ordered = {}
    for key, station in stations.items():
        if key == "verify":
            ordered.update(checks)
        if station.get("role") != "check":
            ordered[key] = station
    stations.clear()
    stations.update(ordered)
    for number, station in enumerate(stations.values(), 1):
        station["number"] = number


TERMINALS = {"stop", "complete"}
ACTIONS = {
    "agent": {"pass", "failed", "revise", "questions"},
    "human": {"approve", "revise", "reject"},
    "script": {"pass", "failed"},
}
FEATURE_ROLES = {
    "specify": "specify",
    "plan_review": "plan_review",
    "approval": "approval",
    "implement": "implement",
    "frontend": "frontend",
    "verify": "verify",
    "review": "review",
    "second_review": "second_review",
    "result": "result",
    "rework": "rework",
}
FEATURE_DISPLAY = {
    "specify": ("draft", "Brief", "think", []),
    "plan_review": ("scan", "Planreview", "scan", []),
    "approval": ("stamp", "Freigabe", "stamp", []),
    "implement": ("build", "Bauen", "build", ["base", "core", "top"]),
    "frontend": ("build", "Frontend", "build", ["top"]),
    "verify": ("flask", "Prüfen", "scan", ["fins"]),
    "review": ("lens", "Review", "scan", ["nose"]),
    "second_review": ("shield", "2. Meinung", "scan", ["nose"]),
    "result": ("launch", "Übergabe", "none", []),
    "rework": ("wrench", "Nacharbeit", "inspect", []),
    "check": ("flask", None, "scan", []),
}


def resolve_feature(source, standard):
    """Translate the legacy v1 feature defaults to an explicit execution snapshot."""
    graph = deepcopy(source)
    graph["engine"] = 1
    graph["line_label"] = "Standardlinie"
    graph["limits"]["clarifications"] = 10
    stations = graph["stations"]
    if graph.get("publish", {}).get("mode") == "none":
        del stations["result"]
        for station in stations.values():
            if station["next"].get("pass") == "result":
                station["next"]["pass"] = "complete"
    templates = standard["stations"]
    for key, station in stations.items():
        role = FEATURE_ROLES.get(key, "check")
        icon, short, work, parts = FEATURE_DISPLAY[role]
        default = templates.get(key, {}).get("label")
        if role == "implement" and "frontend" in stations:
            default, short, parts = "Backend umsetzen", "Backend", ["base", "core"]
        if role == "frontend":
            default = "Frontend umsetzen"
        if role == "second_review":
            default = "Zweite Meinung"
        station.update(
            role=role,
            display={
                "icon": icon,
                "short": (short if station["label"] == default else None) or station["label"],
                "work": work,
                "parts": parts,
            },
            advance="approve" if station["kind"] == "human" else "pass",
            requires_approval=role not in {"specify", "plan_review", "approval"},
            retry={},
        )
        routes = station["next"]
        if role == "result":
            routes["pass"] = "complete"
        elif not routes.get("pass") and role in {"review", "second_review"}:
            routes["pass"] = "complete"
        if role in {"specify", "plan_review", "approval"}:
            station["retry"].update(
                {outcome: "plan_revisions" for outcome, to in routes.items() if to == graph["start"]}
            )
        if role == "specify":
            station["retry"]["questions"] = "clarifications"
        if role == "plan_review":
            station["ask_human"] = False
        for outcome, target in routes.items():
            if target == "rework":
                station["retry"][outcome] = "rework"
        station["outcomes"] = list(routes)
    # A resumed candidate repeats every check, including the first newly inserted check.
    builder = "frontend" if "frontend" in stations else "implement"
    graph["resume"] = {"implementation": "implement", "verification": stations[builder]["next"]["pass"]}
    graph["retry_counters"] = {"plan_revisions": "revision"}
    # The feature policy supplies the ordered evidence needed for a handoff.
    # Record-only workflows do not inherit this policy.
    graph["required_passes"] = [
        key for key in sorted(stations, key=lambda key: stations[key]["number"])
        if stations[key]["role"] in {"check", "verify", "review", "second_review", "result"}
    ]
    return validate_graph(graph)


def validate_graph(graph):
    """Validate an explicit graph before compiling it. Every cycle has a bounded edge."""
    stations = graph["stations"]
    if graph.get("engine") != 1 or not 1 <= len(stations) <= 64 or graph["start"] not in stations:
        raise ValueError("Die Linie braucht eine gültige Startstation und höchstens 64 Stationen.")
    numbers = set()
    for key, station in stations.items():
        if (
            not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key)
            or key.startswith("engine_")
            or key in TERMINALS | {"failure"}
        ):
            raise ValueError(f"Ungültige Stations-ID: {key}")
        kind = station["kind"]
        routes = station["next"]
        retry = station.get("retry", {})
        number = station["number"]
        if type(number) is not int or number < 1 or number in numbers:
            raise ValueError(f"{key}: Stationsnummern müssen eindeutig und positiv sein.")
        numbers.add(number)
        if (
            kind not in ACTIONS
            or not isinstance(station.get("role"), str)
            or not station["role"]
            or not isinstance(station.get("label"), str)
            or not station["label"].strip()
            or set(station["outcomes"]) != routes.keys()
            or not routes.keys() <= ACTIONS[kind]
            or station["advance"] not in routes
            or any(not isinstance(to, str) or to not in stations.keys() | TERMINALS for to in routes.values())
            or not retry.keys() <= routes.keys()
            or any(
                type(graph["limits"].get(limit)) is not int or not 0 <= graph["limits"][limit] <= 10
                for limit in retry.values()
            )
        ):
            raise ValueError(f"{key}: Stationsart, Ergebnisse, Ziele oder Rückwege sind ungültig.")
    visiting, visited = set(), set()

    def visit(key):
        if key in visiting:
            raise ValueError(f"{key}: Ein Rückweg braucht ein Ausführungslimit.")
        if key in TERMINALS or key in visited:
            return
        visiting.add(key)
        station = stations[key]
        for outcome, target in station["next"].items():
            if outcome not in station.get("retry", {}):
                visit(target)
        visiting.remove(key)
        visited.add(key)

    for key in stations:
        visit(key)
    reachable = set()
    todo = [(graph["start"], False)]
    while todo:
        key, approved = todo.pop()
        if key in TERMINALS or (key, approved) in reachable:
            continue
        reachable.add((key, approved))
        station = stations[key]
        if station.get("requires_approval") and not approved:
            raise ValueError(f"{key}: Die menschliche Freigabe darf nicht umgangen werden.")
        todo.extend(
            (
                target,
                approved
                or station["kind"] == "human"
                and station["role"] == "approval"
                and outcome == "approve",
            )
            for outcome, target in station["next"].items()
        )
    if "required_passes" in graph:
        validate_passes(graph)
    return graph


def validate_passes(graph):
    """Every path to completion must pass the full sequence in the same round."""
    required = graph["required_passes"]
    stations = graph["stations"]
    if not required or not set(required) <= stations.keys() or len(set(required)) != len(required):
        raise ValueError("Die Pflichtfolge der Linie ist ungültig.")
    pending = [(graph["start"], 0)]
    seen = set()
    while pending:
        key, index = pending.pop()
        if key == "stop" or (key, index) in seen:
            continue
        seen.add((key, index))
        if key == "complete":
            if index != len(required):
                raise ValueError("Abschluss ohne vollständige Pflichtfolge.")
            continue
        if key in required and (index == len(required) or key != required[index]):
            raise ValueError(f"{key}: Pflichtprüfung oder Review übersprungen.")
        for outcome, target in stations[key]["next"].items():
            # A failed check or revision request invalidates earlier passes.
            following = index + 1 if key in required and outcome == "pass" else 0
            pending.append((target, following))


def role(graph, key):
    """Read resolved roles and support attempts already running on the previous graph."""
    return graph["stations"].get(key, {}).get("role", key)
