"""Read a complete feature graph. Only the project supplies stages and transitions."""

from copy import deepcopy

from . import feature_layout as layout, project_graph, result_routes


def read(feature, workflows):
    from . import factory_config, publication

    required = {"start", "stations"}
    optional = {"sandbox", "acceptance", "benchmark", "inactive_stations", "publish", "limits"} | result_routes.KEYS
    if not required <= feature.keys() or feature.keys() - required - optional:
        raise ValueError("An explicit feature needs start and stations.")
    policy = feature.get("publish", {"mode": "none", "automatic": False, "draft": True, "target": "main"})
    if not isinstance(policy, dict) or not {"mode", "automatic", "draft", "target"} <= policy.keys():
        raise ValueError("Choose publication mode, automatic, draft and target explicitly.")
    stations = feature["stations"]
    if not isinstance(stations, dict) or not stations or len(stations) > 64:
        raise ValueError("Define every station in workflows.feature.stations.")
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
    graph = {"version": 1, "name": "Startup Factory", "explicit": True,
             "start": feature["start"], "limits": limits, "stations": nodes,
             "publish": publication.validate({"body": "$summary", **policy})}
    for field in ("acceptance", "benchmark", "sandbox", "inactive_stations"):
        if field in feature:
            graph[field] = deepcopy(feature[field])
    result_routes.merge(graph, feature, workflows=workflows)
    return factory_config.validate_flow(graph)


def write(graph, workflows):
    """Emit the complete reviewed graph. Do not copy engine permissions or display state."""
    feature = {k: deepcopy(graph[k]) for k in ("start", "acceptance", "benchmark", "limits", "sandbox", "inactive_stations")
               if k in graph}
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
    workflows["feature"] = feature
    return {"version": 1, "workflows": workflows}
