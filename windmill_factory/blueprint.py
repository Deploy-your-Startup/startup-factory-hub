"""Read a complete feature graph. Only the project supplies stages and transitions."""

from copy import deepcopy

from . import feature_layout as layout, result_routes


def read(feature, workflows):
    from . import factory_config, publication

    required = {"start", "stations", "publish", "limits"}
    optional = {"sandbox", "acceptance", "inactive_stations"} | result_routes.KEYS
    if not required <= feature.keys() or feature.keys() - required - optional:
        raise ValueError("An explicit feature needs start, stations, limits and publish.")
    policy = feature["publish"]
    if not isinstance(policy, dict) or not {"mode", "automatic", "draft", "target"} <= policy.keys():
        raise ValueError("Choose publication mode, automatic, draft and target explicitly.")
    stations = feature["stations"]
    if not isinstance(stations, dict) or not stations or len(stations) > 64:
        raise ValueError("Define every station in workflows.feature.stations.")
    if not isinstance(feature["start"], str):
        raise ValueError("Choose a start station.")
    nodes = {}
    for key, raw in stations.items():
        if not isinstance(key, str) or not isinstance(raw, dict) or not {"kind", "on"} <= raw.keys():
            raise ValueError(f"{key}: Define kind and on explicitly.")
        if raw.keys() - factory_config.OPTIONS - {"role", "kind", "on"} or not isinstance(raw["on"], dict):
            raise ValueError(f"{key}: Invalid station settings.")
        node = {k: deepcopy(v) for k, v in raw.items() if k != "on"}
        node.setdefault("label", key.replace("_", " ").capitalize())
        node["next"] = {outcome: result_routes.destination(edge, key) for outcome, edge in raw["on"].items()}
        nodes[key] = node
    names = layout.aliases(nodes)
    options = {spec["option"]: role in names for role, spec in layout.SPECS.items() if "option" in spec}
    if not nodes.get(names.get("verify"), {}).get("checks"):
        raise ValueError("Declare the verification checks explicitly.")
    terminal = nodes.get(names.get("result"))
    if not terminal or terminal["next"].pop("pass", None) != "complete":
        raise ValueError("Declare the final handoff and its pass transition to complete.")
    # Number in execution order, independent of YAML key order.
    current = feature["start"]
    seen = set()
    while isinstance(current, str) and current in nodes and current not in seen:
        seen.add(current)
        node = nodes[current]
        node["number"] = len(seen)
        current = node["next"].get(layout.advance(node))
    if nodes.keys() - seen != {names.get("rework")}:
        raise ValueError("The success path must reach every station except rework.")
    nodes[names["rework"]]["number"] = len(nodes)
    first_check = min(
        (key for key, node in nodes.items() if node.get("role", key) in ("check", "verify")),
        key=lambda key: nodes[key]["number"],
    )
    for role in ("review", "second_review"):
        if role in names and nodes[names[role]]["next"].pop("questions", None) != first_check:
            raise ValueError("Review questions must return to the first check.")
    graph = {"version": 1, "name": "Startup Factory", "explicit": True, "line": options,
             "start": feature["start"], "limits": deepcopy(feature["limits"]), "stations": nodes,
             "publish": publication.validate({"body": "$summary", **policy})}
    for field in ("acceptance", "sandbox", "inactive_stations"):
        if field in feature:
            graph[field] = deepcopy(feature[field])
    result_routes.merge(graph, feature, workflows=workflows)
    return factory_config.validate_flow(graph)


def write(graph, workflows):
    """Emit the complete reviewed graph. Do not copy engine permissions or display state."""
    feature = {k: deepcopy(graph[k]) for k in ("start", "acceptance", "limits", "sandbox", "inactive_stations")
               if k in graph}
    feature["publish"] = deepcopy(graph["publish"])
    feature["stations"] = {}
    for key, item in sorted(graph["stations"].items(), key=lambda pair: pair[1]["number"]):
        node = {k: deepcopy(v) for k, v in item.items() if k not in {"number", "next"}}
        node["on"] = deepcopy(item["next"])
        if item.get("role", key) == "result":
            node["on"]["pass"] = "complete"
        if item.get("role", key) in ("review", "second_review"):
            node["on"]["questions"] = next(k for k, n in feature["stations"].items()
                                            if n.get("role", k) in ("check", "verify"))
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
