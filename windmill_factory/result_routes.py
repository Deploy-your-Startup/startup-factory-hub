"""Compile delivery routes for a pinned, verified result. No station name grants an operation."""

import re
from copy import deepcopy

OPERATIONS = {
    "git_merge": (set(), {"clean", "conflict", "failed"}),
    "changed_files": ({"paths"}, {"matched", "unmatched", "failed"}),
    "workflow": ({"workflow"}, {"completed", "failed"}),
}
TERMINALS = {"complete", "stop"}
KEYS = {"routing", "release_check"}
TARGETS = {"clean": {"complete", "stop"}, "conflict": {"integration", "stop"}, "failed": {"stop"}}


def destination(edge, name):
    """Both the feature line and its result graph accept short and long edges."""
    if isinstance(edge, dict) and set(edge) == {"to"}:
        edge = edge["to"]
    if not isinstance(edge, str) or not edge:
        raise ValueError(f"{name}: Übergang benötigt ein Ziel.")
    return edge


def validate(policy):
    if (
        not isinstance(policy, dict)
        or set(policy) != {"check", "next"}
        or policy["check"] != "git_merge"
        or not isinstance(policy["next"], dict)
        or set(policy["next"]) != set(TARGETS)
    ):
        raise ValueError("release_check benötigt git_merge und die Wege clean, conflict und failed.")
    for outcome, target in policy["next"].items():
        if not isinstance(target, str) or target not in TARGETS[outcome]:
            raise ValueError(f"release_check: Ungültiges Ziel für {outcome}.")
    return policy


def resolve(raw):
    if not isinstance(raw, dict) or set(raw) != {"check", "on"} or not isinstance(raw["on"], dict):
        raise ValueError("release_check benötigt check und on.")
    routes = {key: destination(edge, "release_check") for key, edge in raw["on"].items()}
    return validate({"check": raw["check"], "next": routes})


def _paths(paths):
    if not isinstance(paths, list) or not 1 <= len(paths) <= 100:
        raise ValueError("routing: changed_files benötigt eine Liste aus 1 bis 100 Pfadmustern.")
    for path in paths:
        if (
            not isinstance(path, str)
            or not 1 <= len(path) <= 512
            or path != path.strip()
            or not path.isprintable()
            or any(char in path for char in "\\:[]")
            or any(part in {"", ".", "..", ".git", ".factory"} for part in path.split("/"))
        ):
            raise ValueError("routing: Erwartet wird ein relatives Pfadmuster mit optionalen * und ?.")


def _nodes(value):
    if (
        not isinstance(value, dict)
        or set(value) != {"start", "stations"}
        or not isinstance(value["stations"], dict)
        or not 1 <= len(value["stations"]) <= 64
        or not isinstance(value["start"], str)
        or value["start"] not in value["stations"]
    ):
        raise ValueError("routing benötigt eine Startstation und 1 bis 64 Stationen.")
    return value["stations"]


def resolve_graph(raw):
    nodes = {}
    for key, item in _nodes(raw).items():
        if not isinstance(item, dict) or not isinstance(item.get("on"), dict) or "next" in item:
            raise ValueError(f"routing: {key} benötigt Übergänge unter on.")
        routes = {}
        for outcome, edge in item["on"].items():
            target = destination(edge, f"routing: {key}")
            routes[outcome] = "complete" if target == "publish" else target
        nodes[key] = {field: value for field, value in item.items() if field != "on"}
        nodes[key]["next"] = routes
    return validate_graph({"start": raw["start"], "stations": nodes})


def _validate_node(key, node):
    if (
        not isinstance(key, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", key)
        or key in TERMINALS | {"publish"}
        or not isinstance(node, dict)
    ):
        raise ValueError(f"routing: Ungültige Station {key}.")
    operation = node.get("uses")
    if not isinstance(operation, str) or operation not in OPERATIONS:
        raise ValueError(f"routing: Unbekannte Operation bei {key}.")
    fields, outcomes = OPERATIONS[operation]
    routes = node.get("next")
    if (
        set(node) != fields | {"uses", "next"}
        or not isinstance(routes, dict)
        or set(routes) != outcomes
        or any(not isinstance(target, str) for target in routes.values())
    ):
        raise ValueError(f"routing: {key} benötigt die Felder und Ergebnisse von {operation}.")
    if routes["failed"] != "stop":
        raise ValueError(f"routing: {key} muss bei fehlgeschlagener Prüfung stoppen.")
    if operation == "changed_files":
        _paths(node["paths"])
    if operation == "workflow" and (
        node["workflow"] != "integration" or routes["completed"] not in TERMINALS
    ):
        raise ValueError(
            "routing: Nur die Integrationslinie mit anschließendem Abschluss oder Stopp ist erlaubt."
        )


def validate_graph(value):
    """Check all paths, including fan-in. Only a genuine conflict supplies two workflow inputs."""
    nodes = _nodes(value)
    for key, node in nodes.items():
        _validate_node(key, node)
    if sum(node["uses"] == "workflow" for node in nodes.values()) > 1:
        raise ValueError("routing: Die Integrationslinie darf nur einmal eingebunden werden.")
    active, visited = set(), set()

    def visit(key, incoming=None):
        if key == "stop":
            return
        if key not in nodes and key != "complete":
            raise ValueError(f"routing: Unbekanntes Ziel {key}.")
        workflow = key != "complete" and nodes[key]["uses"] == "workflow"
        if incoming == "conflict" and not workflow:
            raise ValueError(
                "routing: Ein Git-Konflikt muss die Integration starten oder die Übergabe stoppen."
            )
        if workflow and incoming != "conflict":
            raise ValueError("routing: Nur bei einem Git-Konflikt darf die Integrationslinie starten.")
        if key == "complete" or key in visited:
            return
        if key in active:
            raise ValueError(f"routing: Die Station {key} führt zu einem Zyklus.")
        active.add(key)
        for outcome, target in nodes[key]["next"].items():
            visit(target, outcome)
        active.remove(key)
        visited.add(key)

    visit(value["start"])
    if visited != nodes.keys():
        raise ValueError("routing: Alle Stationen müssen erreichbar sein.")
    return value


def configured(flow):
    return any(key in flow and flow[key] is not False for key in KEYS)


def graph(flow):
    """Compile older pinned checks to the same executable graph without mutating their snapshot."""
    if KEYS <= flow.keys():
        raise ValueError("routing und release_check dürfen nicht gleichzeitig gesetzt sein.")
    if not configured(flow):
        return None
    if "routing" in flow:
        return validate_graph(flow["routing"])
    routes = validate(flow["release_check"])["next"]
    nodes = {"release_check": {"uses": "git_merge", "next": dict(routes)}}
    if routes["conflict"] == "integration":
        nodes["integration"] = {
            "uses": "workflow",
            "workflow": "integration",
            "next": {"completed": "complete", "failed": "stop"},
        }
    return validate_graph({"start": "release_check", "stations": nodes})


def merge(flow, source, *, hub=False, keep_opt_out=False):
    """Routing is inherited as a unit. A project may replace or explicitly disable either form."""
    keys = KEYS.intersection(source)
    if not keys:
        return
    if len(keys) > 1:
        raise ValueError("routing und release_check dürfen nicht gleichzeitig gesetzt sein.")
    key = keys.pop()
    rule = source[key]
    if rule is not False:
        if key == "release_check":
            rule = validate(rule) if hub and isinstance(rule, dict) and "next" in rule else resolve(rule)
        elif hub and all(isinstance(node, dict) and "next" in node for node in _nodes(rule).values()):
            validate_graph(rule)
        else:
            rule = resolve_graph(rule)
    for field in KEYS:
        flow.pop(field, None)
    if rule is not False or keep_opt_out:
        flow[key] = deepcopy(rule)
