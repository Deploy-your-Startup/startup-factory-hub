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


def _nodes(value, *, nested=False):
    optional = {"label"} if nested else {"workflows"}
    if (
        not isinstance(value, dict)
        or set(value) - optional != {"start", "stations"}
        or not isinstance(value["stations"], dict)
        or not 1 <= len(value["stations"]) <= 64
        or not isinstance(value["start"], str)
        or value["start"] not in value["stations"]
    ):
        raise ValueError("routing benötigt eine Startstation und 1 bis 64 Stationen.")
    return value["stations"]


def _resolve_line(raw, *, nested=False):
    nodes = {}
    for key, item in _nodes(raw, nested=nested).items():
        if not isinstance(item, dict) or not isinstance(item.get("on"), dict) or "next" in item:
            raise ValueError(f"routing: {key} benötigt Übergänge unter on.")
        routes = {}
        for outcome, edge in item["on"].items():
            target = destination(edge, f"routing: {key}")
            routes[outcome] = "complete" if target == "publish" else target
        nodes[key] = {field: value for field, value in item.items() if field != "on"}
        nodes[key]["next"] = routes
    return {**raw, "stations": nodes}


def resolve_graph(raw):
    graph = _resolve_line(raw)
    if "workflows" in graph:
        graph["workflows"] = {
            name: _resolve_line(line, nested=True) for name, line in _definitions(graph).items()
        }
    return validate_graph(graph)


def _definitions(graph):
    if not isinstance(graph, dict):
        raise ValueError("routing benötigt eine Zuordnung.")
    definitions = graph.get("workflows", {})
    if not isinstance(definitions, dict) or len(definitions) > 63:
        raise ValueError("routing: Erwartet werden höchstens 63 benannte Produktionslinien.")
    for name in definitions:
        if (
            not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name)
            or name in TERMINALS | {"publish", "integration", "feature", "discovery", "experiment", "portfolio"}
        ):
            raise ValueError(f"routing: Ungültiger oder reservierter Linienname {name}.")
    return definitions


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
    if operation == "workflow":
        if not isinstance(node["workflow"], str):
            raise ValueError(f"routing: {key} benötigt eine Produktionslinie.")
        if node["workflow"] == "integration" and routes["completed"] not in TERMINALS:
            raise ValueError("routing: Die Integrationslinie muss mit Abschluss oder Stopp enden.")


def _validate_line(line, *, nested):
    """Within a line only a Git conflict supplies the two inputs for integration."""
    nodes = _nodes(line, nested=nested)
    if "label" in line:
        label = line["label"]
        if not isinstance(label, str) or not label.strip() or len(label) > 100 or not label.isprintable():
            raise ValueError("routing: Eine Linienbezeichnung benötigt 1 bis 100 druckbare Zeichen.")
    for key, node in nodes.items():
        _validate_node(key, node)
    active, visited = set(), set()

    def visit(key, incoming=None):
        if key == "stop":
            return
        if key not in nodes and key != "complete":
            raise ValueError(f"routing: Unbekanntes Ziel {key}.")
        integration = key != "complete" and nodes[key].get("workflow") == "integration"
        if incoming == "conflict" and not integration:
            raise ValueError(
                "routing: Ein Git-Konflikt muss die Integration starten oder die Übergabe stoppen."
            )
        if integration and incoming != "conflict":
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

    visit(line["start"])
    if visited != nodes.keys():
        raise ValueError("routing: Alle Stationen müssen erreichbar sein.")


def integration_route(graph):
    """Validate every call site and bind the sole asynchronous continuation.

    Count each call even if the same definition is reused. This also bounds DAGs
    whose expanded execution would be exponentially larger than their source.
    """
    definitions = _definitions(graph)
    active, visited = set(), set()
    budget, continuation = 64, None

    def walk(name, line, terminal):
        nonlocal budget, continuation
        if name in active:
            raise ValueError(f"routing: Zyklischer Aufruf der Linie {name}.")
        if name not in visited:
            _validate_line(line, nested=name is not None)
        budget -= len(line["stations"])
        if budget < 0:
            raise ValueError("routing: Die aufgelöste Übergabe darf höchstens 64 Stationen enthalten.")
        active.add(name)
        for key, node in line["stations"].items():
            if node["uses"] != "workflow":
                continue
            target = node["workflow"]
            after = node["next"]["completed"]
            if target == "integration":
                if continuation is not None:
                    raise ValueError("routing: Die Integrationslinie darf nur einmal eingebunden werden.")
                if terminal is None:
                    raise ValueError("routing: Nach einer asynchronen Integration ist nur Abschluss oder Stopp möglich.")
                continuation = {
                    "station": key, "next": {"completed": terminal if after == "complete" else "stop", "failed": "stop"}
                }
                if name is not None:
                    continuation["line"] = name
            elif target in definitions:
                # The child has its own approval, checks and handoff. Never bypass
                # a caller's further checks by handing off to it asynchronously.
                end = terminal
                if after not in TERMINALS:
                    end = None
                elif after == "stop" and end is not None:
                    end = "stop"
                walk(target, definitions[target], end)
            else:
                raise ValueError(f"routing: Unbekannte Produktionslinie {target}.")
        active.remove(name)
        visited.add(name)

    walk(None, graph, "complete")
    if definitions.keys() - visited:
        raise ValueError("routing: Alle benannten Produktionslinien müssen erreichbar sein.")
    return continuation


def validate_graph(value):
    integration_route(value)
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


def _experiment(flow, source, definitions, *, hub, keep_opt_out):
    """The owner decision on a measured experiment can start a new feature with its own gates."""
    if "experiment" in definitions:
        rule = definitions.pop("experiment")
        if "experiment_handoff" in source:
            raise ValueError("Doppelte Regel für das Produktexperiment.")
        if rule is not False:
            if rule != {"on": {"approved": {"workflow": "feature"}}}:
                raise ValueError("workflows.experiment benötigt on.approved.workflow: feature.")
            rule = {"workflow": "feature"}
    elif hub and "experiment_handoff" in source:
        rule = source["experiment_handoff"]
        if rule is not False and rule != {"workflow": "feature"}:
            raise ValueError("Ungültige Folge für das Produktexperiment.")
    else:
        return
    flow.pop("experiment_handoff", None)
    if rule is not False or keep_opt_out:
        flow["experiment_handoff"] = deepcopy(rule)


def merge(flow, source, *, hub=False, keep_opt_out=False, workflows=None):
    """Inherit the release graph as a unit and the experiment handoff independently."""
    if hub:
        workflows = source.get("workflows", {})
    elif workflows is None:
        workflows = {}
    if not isinstance(workflows, dict):
        raise ValueError("workflows benötigt eine Zuordnung.")
    definitions = dict(workflows)
    _experiment(flow, source, definitions, hub=hub, keep_opt_out=keep_opt_out)
    if "integration" in definitions or (hub and "integration_workflow" in source):
        from windmill_factory import integration_line

        if "integration" in definitions and "integration_workflow" in source:
            raise ValueError("Doppelte Integrationslinie.")
        recipe = definitions.pop("integration", source.get("integration_workflow"))
        flow.pop("integration_workflow", None)
        if recipe is not False:
            flow["integration_workflow"] = integration_line.validate(recipe)
        elif keep_opt_out:
            flow["integration_workflow"] = False
    if hub and flow is source:
        flow.pop("workflows", None)
    keys = KEYS.intersection(source)
    if definitions and ("routing" not in source or not isinstance(source["routing"], dict)):
        raise ValueError("routing: Benannte Linien benötigen eine Übergabe auf derselben Ebene.")
    if not keys:
        return
    if len(keys) > 1:
        raise ValueError("routing und release_check dürfen nicht gleichzeitig gesetzt sein.")
    key = keys.pop()
    rule = source[key]
    if rule is not False:
        if definitions:
            if "workflows" in rule:
                raise ValueError("routing: Doppelte Definition der Produktionslinien.")
            rule = {**rule, "workflows": definitions}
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
