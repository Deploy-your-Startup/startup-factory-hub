"""Read a project's complete lines. Only the project supplies stages and transitions."""

import re
from copy import deepcopy

from . import feature_layout as layout, project_graph, result_routes


DEFAULT = "feature"
# These belong to the feature line or to another part of the Hub. None accepts an order.
RESERVED = {"discovery", "experiment", "integration"}
IDENTIFIER = re.compile(r"[a-z][a-z0-9_-]{0,47}")


def calls(workflow):
    """Names of the workflows that this declaration hands its result to."""
    if not isinstance(workflow, dict):
        return set()
    blocks = [workflow, workflow.get("routing")]
    return {
        node["workflow"]
        for block in blocks if isinstance(block, dict) and isinstance(block.get("stations"), dict)
        for node in block["stations"].values()
        if isinstance(node, dict) and node.get("uses") == "workflow" and isinstance(node.get("workflow"), str)
    }


def closure(workflows, name):
    """All delivery workflows reached from one line."""
    seen, pending = set(), [name]
    while pending:
        for target in calls(workflows.get(pending.pop())) - seen:
            seen.add(target)
            pending.append(target)
    return seen


def lines(workflows):
    """Startable lines in file order. A workflow called by another one only handles its result."""
    called = set().union(*(calls(item) for item in workflows.values()))
    names = [name for name in workflows if name == DEFAULT or name not in called | RESERVED]
    for name in names:
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in result_routes.TERMINALS | {"publish", "portfolio"}:
            raise ValueError(f"Invalid or reserved line name {name}.")
    reached = set(names).union(*(closure(workflows, name) for name in names))
    if DEFAULT not in names and (lost := workflows.keys() - reached - RESERVED):
        raise ValueError("No line reaches these workflows: " + ", ".join(sorted(lost)))
    return names


def default(names):
    return DEFAULT if DEFAULT in names else names[0]


def select(workflows, name=None):
    """Return one line with only the delivery workflows it calls."""
    names = lines(workflows)
    if not names:
        raise ValueError("Declare at least one complete line under workflows in factory.yaml.")
    name = name or default(names)
    if name not in names:
        raise ValueError(f"factory.yaml has no line named {name}. Available: " + ", ".join(names))
    if name == DEFAULT:
        # Unreached definitions stay visible to the existing reachability check.
        others = set(names)
        for item in names:
            if item != name:
                others |= closure(workflows, item)
        others -= closure(workflows, name) | RESERVED
        return name, {k: v for k, v in workflows.items() if k not in others | {name, "discovery"}}
    reached = closure(workflows, name)
    if reached & (RESERVED | {DEFAULT}):
        raise ValueError(f"{name}: Only the feature line can hand over to the integration line. Route a conflict to stop.")
    return name, {k: v for k, v in workflows.items() if k in reached}


def read(feature, workflows, workflow_id=DEFAULT, language=None):
    from . import factory_config, publication

    required = {"start", "stations"}
    optional = {"label", "sandbox", "acceptance", "benchmark", "inactive_stations", "publish", "limits"} | result_routes.KEYS
    if not required <= feature.keys() or feature.keys() - required - optional:
        raise ValueError(f"{workflow_id}: A complete line needs start and stations and accepts only known settings.")
    policy = feature.get("publish", {"mode": "none", "automatic": False, "draft": True, "target": "main"})
    if not isinstance(policy, dict) or not {"mode", "automatic", "draft", "target"} <= policy.keys():
        raise ValueError("Choose publication mode, automatic, draft and target explicitly.")
    stations = feature["stations"]
    if not isinstance(stations, dict) or not stations or len(stations) > 64:
        raise ValueError(f"Define every station in workflows.{workflow_id}.stations.")
    if not isinstance(feature["start"], str):
        raise ValueError("Choose a start station.")
    nodes = {}
    for key, raw in stations.items():
        if not isinstance(key, str) or not isinstance(raw, dict) or "on" not in raw or not ({"kind", "uses"} & raw.keys()):
            raise ValueError(f"{key}: Define uses or kind and the outgoing routes.")
        if raw.keys() - factory_config.OPTIONS - {"uses", "action", "role", "kind", "on", "retry_limits"} or not isinstance(raw["on"], dict):
            raise ValueError(f"{key}: Invalid station settings.")
        node = {k: deepcopy(v) for k, v in raw.items() if k != "on"}
        node.setdefault("label", key.replace("_", " ").capitalize())
        node["next"] = {outcome: result_routes.destination(edge, key) for outcome, edge in raw["on"].items()}
        nodes[key] = node
    ordered = project_graph.order(feature["start"], nodes)
    project_graph.bind_operations(nodes, ordered, importing=True)
    for number, key in enumerate(ordered, 1):
        nodes[key]["number"] = number
    limits = {"plan_revisions": 3, "rework": 3, "agent_turns": 30, "step_seconds": 900}
    if not isinstance(feature.get("limits", {}), dict):
        raise ValueError("Invalid execution limits.")
    limits.update(feature.get("limits", {}))
    label = feature.get("label", title(workflow_id))
    if not isinstance(label, str) or not label.strip() or len(label) > 100 or not label.isprintable():
        raise ValueError(f"{workflow_id}: A line label needs 1 to 100 printable characters.")
    graph = {"version": 1, "name": label.strip(), "explicit": True,
             **({"workflow_id": workflow_id} if workflow_id != DEFAULT else {}),
             **({"language": language} if language is not None else {}),
             "start": feature["start"], "limits": limits, "stations": nodes,
             "publish": publication.validate({"body": "$summary", **policy})}
    for field in ("acceptance", "benchmark", "sandbox", "inactive_stations"):
        if field in feature:
            graph[field] = deepcopy(feature[field])
    result_routes.merge(graph, feature, workflows=workflows)
    return factory_config.validate_flow(graph)


def title(workflow_id):
    if workflow_id == DEFAULT:
        return "Startup Factory"
    return re.sub("[_-]", " ", workflow_id).capitalize()


def write(graph, workflows):
    """Emit the complete reviewed graph. Do not copy engine permissions or display state."""
    feature = {k: deepcopy(graph[k]) for k in ("start", "acceptance", "benchmark", "limits", "sandbox", "inactive_stations")
               if k in graph}
    workflow_id = graph.get("workflow_id", DEFAULT)
    if graph.get("explicit") and graph["name"] != title(workflow_id):
        feature = {"label": graph["name"], **feature}
    feature["publish"] = deepcopy(graph["publish"])
    feature["stations"] = {}
    for key, item in sorted(graph["stations"].items(), key=lambda pair: pair[1]["number"]):
        node = {k: deepcopy(v) for k, v in item.items() if k not in {"number", "next"}}
        node["on"] = deepcopy(item["next"])
        if "uses" in node:
            node.pop("kind", None)
            node.pop("role", None)
        if not graph.get("explicit"):
            if item.get("role", key) == "result":
                node["on"]["pass"] = "complete"
            if item.get("role", key) in ("review", "second_review"):
                node["on"]["questions"] = next(k for k, n in feature["stations"].items()
                                                if n.get("role", k) in ("check", "verify"))
            if graph["publish"]["mode"] == "none":
                if item.get("role", key) == "result":
                    continue
                node["on"] = {outcome: "complete" if target == layout.aliases(graph["stations"]).get("result")
                              else target for outcome, target in node["on"].items()}
        feature["stations"][key] = node
    for field in result_routes.KEYS:
        if field not in graph:
            continue
        rule = feature[field] = deepcopy(graph[field])
        if rule is False:
            continue
        if field == "release_check":
            rule["on"] = rule.pop("next")
        else:
            named = rule.pop("workflows", {})
            for block in (rule, *named.values()):
                for station in block["stations"].values():
                    station["on"] = station.pop("next")
            workflows.update(named)
    if graph.get("integration_workflow"):
        workflows["integration"] = deepcopy(graph["integration_workflow"])
    workflows[workflow_id] = feature
    language = {"language": graph["language"]} if "language" in graph else {}
    return {"version": 1, **language, "workflows": workflows}
