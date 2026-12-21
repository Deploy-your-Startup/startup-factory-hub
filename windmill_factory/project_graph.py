"""Compile a project's own edges into Windmill capabilities. No station is inserted."""

from copy import deepcopy

from . import line

# A role selects executable code and permissions, never a successor or a starting point.
CAPABILITIES = {
    "specify": ("agent", "draft_plan", "draft", "think", []),
    "plan_review": ("agent", "review_plan", "scan", "scan", []),
    "approval": ("human", "approve_plan", "stamp", "stamp", []),
    "implement": ("agent", "build", "build", "build", ["base", "core", "top"]),
    "frontend": ("agent", "build_followup", "build", "build", ["top"]),
    "check": ("script", "check_candidate", "flask", "scan", []),
    "verify": ("script", "verify_candidate", "flask", "scan", ["fins"]),
    "review": ("agent", "review_candidate", "lens", "scan", ["nose"]),
    "second_review": ("agent", "review_candidate", "shield", "scan", []),
    "result": ("script", "handoff", "launch", "none", []),
    "rework": ("script", "relay_feedback", "wrench", "inspect", []),
}


def bindings(stations):
    """Keep station IDs distinct. Only run-wide state has a single owner."""
    result = {}
    for key, node in stations.items():
        role = node.get("role", key)
        if not isinstance(role, str) or role not in CAPABILITIES:
            raise ValueError(f"{key}: Unknown execution role.")
        if role in result and role in {"specify", "approval", "verify", "result"}:
            raise ValueError(f"{key}: Duplicate owner for {role}.")
        result.setdefault(role, []).append(key)
    return result


def options(names):
    """Report what exists for older clients. These values never choose the execution path."""
    return {"plan_review": "plan_review" in names, "review": "review" in names,
            "second_review": "second_review" in names, "split_build": "frontend" in names}


def order(start, nodes):
    """Stable numbering follows successful edges first, then reachable alternatives."""
    seen = []
    pending = [start]
    while pending:
        key = pending.pop()
        if not isinstance(key, str) or key not in nodes.keys() | line.TERMINALS:
            raise ValueError(f"Unknown station target: {key}")
        if key in seen or key in line.TERMINALS:
            continue
        seen.append(key)
        node = nodes[key]
        advance = "approve" if node["kind"] == "human" else "pass"
        routes = node["next"]
        if advance not in routes:
            raise ValueError(f"{key}: Missing {advance} transition.")
        pending.extend(target for outcome, target in routes.items() if outcome != advance)
        pending.append(routes[advance])
    if set(seen) != nodes.keys():
        raise ValueError("Unreachable stations: " + ", ".join(sorted(nodes.keys() - set(seen))))
    return seen


def compile_graph(source):
    graph = deepcopy(source)
    graph.update(engine=1, policy="feature_delivery", line_label=graph["name"])
    nodes = graph["stations"]
    if any("kind" not in station or "label" not in station for station in nodes.values()):
        raise ValueError("A station needs a kind and a label.")
    keys = order(graph["start"], nodes)
    names = bindings({key: nodes[key] for key in keys})
    policy = graph["publish"]
    if policy["mode"] != "none" and "verify" not in names:
        raise ValueError("Delivering a result requires a declared verification station.")
    if policy["mode"] in ("pull_request", "branch") and "result" not in names:
        raise ValueError("Remote publication needs an explicit handoff.")
    if "result" in names and policy["mode"] == "none":
        raise ValueError("Remove the handoff or select a delivery mode.")
    required = []
    graph["limits"].setdefault("clarifications", 10)
    graph["retry_counters"] = {"plan_revisions": "revision"}
    graph["retry_labels"] = {"rework": "Limit for rework reached.", "plan_revisions": "Limit for plan revisions reached.",
                             "clarifications": "Limit for questions reached."}
    for number, key in enumerate(keys, 1):
        node = nodes[key]
        role = node.get("role", key)
        kind, operation, icon, work, parts = CAPABILITIES[role]
        if role == "result" and node["kind"] == "agent" and policy["mode"] == "pull_request":
            kind = "agent"
        if node["kind"] != kind:
            raise ValueError(f"{key}: Invalid job type for {role}.")
        if role in ("verify", "check") and not node.get("checks"):
            raise ValueError(f"{key}: Declare the verification checks explicitly.")
        if (node["next"].get("approve" if kind == "human" else "pass") == "complete" and policy["mode"] != "none"
                and role not in {"result", "review", "second_review", "verify"}):
            raise ValueError("Only a checked candidate can be delivered.")
        if role == "result" and node["next"].get("pass") != "complete":
            raise ValueError("A handoff must finish the line.")
        if role in ("verify", "check", "review", "second_review", "result"):
            required.append(key)
        advance = "approve" if kind == "human" else "pass"
        retry = {}
        for outcome, target in node["next"].items():
            if outcome == advance or target == "stop":
                continue
            if target == "complete":
                raise ValueError(f"{key}: Only a successful outcome can complete an order.")
            if outcome == "questions" and role != "plan_review":
                retry[outcome] = "clarifications"
            elif target in names.get("specify", ()):
                retry[outcome] = "plan_revisions"
            else:
                retry[outcome] = "rework"
        limits = node.get("retry_limits", {})
        if not isinstance(limits, dict) or any(
            outcome not in retry or type(limit) is not int or not 0 <= limit <= graph["limits"][retry[outcome]]
            for outcome, limit in limits.items()
        ):
            raise ValueError(f"{key}: retry_limits must narrow an existing return route within its workflow limit.")
        node.update(number=number, role=role, operation=operation, advance=advance, retry=retry,
                    outcomes=list(node["next"]), display=dict(icon=icon, short=node["label"], work=work, parts=parts),
                    requires_approval="approval" in names and role not in ("specify", "plan_review", "approval"))
        if role == "approval":
            node["grants_approval"] = True
        if role == "plan_review":
            node["ask_human"] = False
    if "verify" in names:
        verified = False
        for key in keys:
            role = nodes[key]["role"]
            if role == "verify":
                verified = True
            if (role in {"review", "second_review", "result"} and not verified) or (
                verified and role in {"frontend", "implement", "check"}
            ):
                raise ValueError("Verify the final build before review or delivery.")
    if required:
        graph["required_passes"] = required
    graph["resume"] = {}
    if "implement" in names:
        graph["resume"]["implementation"] = names["implement"][0]
    if "verify" in names:
        graph["resume"]["verification"] = next(key for key in keys if nodes[key]["role"] in ("verify", "check"))
    line.validate_graph(graph)
    if graph.get("integration_workflow"):
        from . import integration_line
        if not {"implement", "verify", "result"} <= names.keys():
            raise ValueError("Integration requires a build, verification and handoff.")
        integration_line.resolve(graph)
    return graph
