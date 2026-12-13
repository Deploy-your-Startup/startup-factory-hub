"""Validate resolved station graphs independently of the product that supplied them."""

import re

TERMINALS = {"stop", "complete"}
ACTIONS = {
    "agent": {"pass", "failed", "revise", "questions"},
    "human": {"approve", "revise", "reject"},
    "script": {"pass", "failed"},
}


def validate_graph(graph):
    """Validate an explicit graph before compiling it. Every cycle has a bounded edge."""
    stations = graph.get("stations")
    start = graph.get("start")
    if (
        graph.get("engine") != 1 or not isinstance(stations, dict) or not 1 <= len(stations) <= 64
        or not isinstance(start, str) or start not in stations or not isinstance(graph.get("limits"), dict)
    ):
        raise ValueError("Die Linie braucht eine gültige Startstation und höchstens 64 Stationen.")
    numbers = set()
    legacy_approval_roles = is_legacy_feature(graph)
    for key, station in stations.items():
        if (
            not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", key)
            or key.startswith("engine_")
            or key in TERMINALS | {"failure"}
        ):
            raise ValueError(f"Ungültige Stations-ID: {key}")
        if not isinstance(station, dict):
            raise ValueError(f"{key}: Die Station muss eine Zuordnung sein.")
        kind = station.get("kind")
        routes = station.get("next")
        retry = station.get("retry", {})
        number = station.get("number")
        outcomes = station.get("outcomes")
        advance = station.get("advance")
        if type(number) is not int or number < 1 or number in numbers:
            raise ValueError(f"{key}: Stationsnummern müssen eindeutig und positiv sein.")
        numbers.add(number)
        if (
            not isinstance(kind, str) or kind not in ACTIONS
            or not isinstance(routes, dict) or not isinstance(retry, dict)
            or not isinstance(outcomes, list) or not all(isinstance(outcome, str) for outcome in outcomes)
            or not isinstance(advance, str)
            or any(type(station[flag]) is not bool for flag in ("requires_approval", "grants_approval") if flag in station)
            or not isinstance(station.get("role"), str)
            or not station["role"]
            or not isinstance(station.get("label"), str)
            or not station["label"].strip()
            or len(outcomes) != len(routes) or set(outcomes) != routes.keys()
            or not routes.keys() <= ACTIONS[kind]
            or advance not in routes
            or (grants_approval(station, legacy=legacy_approval_roles) and (kind != "human" or "approve" not in routes))
            or any(not isinstance(to, str) or to not in stations.keys() | TERMINALS for to in routes.values())
            or not retry.keys() <= routes.keys()
            or any(
                not isinstance(limit, str)
                or type(graph["limits"].get(limit)) is not int
                or not 0 <= graph["limits"][limit] <= 10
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
                outcome == "approve" if grants_approval(station, legacy=legacy_approval_roles) else approved,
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
    if (
        not isinstance(required, list) or not required
        or any(not isinstance(key, str) or key not in stations for key in required)
        or len(set(required)) != len(required)
    ):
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
            if outcome == stations[key]["advance"]:
                following = index + (key in required)
            else:
                # Non-advancing outcomes require a fresh sequence.
                following = 0
            pending.append((target, following))


def is_legacy_feature(graph):
    return not graph.get("policy") and "required_passes" in graph and graph.get("storage") != "records"


def grants_approval(station, *, legacy=False):
    return station.get("grants_approval", legacy and station["kind"] == "human" and station.get("role") == "approval")


def role(graph, key):
    """Read resolved roles and support attempts already running on the previous graph."""
    return graph["stations"].get(key, {}).get("role", key)


# Kept for historical designer and coach callers.
def choices(changes):
    from windmill_factory.feature_layout import choices

    return choices(changes)


def configure(base, changes, template):
    from windmill_factory.feature_layout import configure

    return configure(base, changes, template)


def resolve_feature(source, standard):
    from windmill_factory.feature_layout import resolve_feature

    return resolve_feature(source, standard)


def validate_result(station, result):
    if (
        not isinstance(result, dict)
        or result.get("status") not in station.get("outcomes", ACTIONS[station["kind"]])
        or not isinstance(result.get("summary"), str)
    ):
        raise ValueError("Ungültiges Prozessergebnis für diese Station.")


def stage_response(run, step):
    return {"run_id": run["id"], **step["result"], "rework": run["rework"]}


def station_actions(station):
    return station.get("actions", station.get("setup", []) + station.get("checks", []))
