"""Compile a project's own edges into Windmill capabilities. No station is inserted."""

from copy import deepcopy

from . import line

# A role selects executable code and permissions, never a successor or a starting point.
CAPABILITIES = {
    "agent": ("agent", "inspect", "lens", "scan", []),
    "action": ("script", "project_action", "wrench", "inspect", []),
    "decision": ("human", "decision", "stamp", "stamp", []),
    "relay": ("script", "forward_values", "wrench", "inspect", []),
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


# Public operations map to the executors supported by existing pinned workers.
# No project IDs, sequencing, commands or permission bits come from this lookup.
OPERATIONS = {
    "agent": "agent", "edit": "implement", "action": "action", "approval": "decision",
    "verify": "verify", "review": "review", "relay": "relay", "deliver": "result",
    "plan": "specify", "review_plan": "plan_review", "approve_plan": "approval",
    "feedback": "rework", "author_pr": "result", "check": "check",
}


def bind_operations(nodes, keys, *, importing=False):
    """Lower project operations without losing their identity on a round trip."""
    receipts = [key for key in keys if nodes[key].get("uses") == "verify"]
    for key in keys:
        node = nodes[key]
        if "uses" not in node:
            if "action" in node or node.get("role", key) in ("agent", "action", "decision", "relay"):
                raise ValueError(f"{key}: Select an operation with uses.")
            continue
        uses = node["uses"]
        if not isinstance(uses, str) or uses not in OPERATIONS:
            raise ValueError(f"{key}: Unknown operation.")
        role = OPERATIONS[uses]
        # All suites must pass on the same candidate. Only the last creates a delivery receipt.
        if uses == "verify" and key != receipts[-1]:
            role = "check"
        kind = "agent" if uses == "author_pr" else CAPABILITIES[role][0]
        if importing:
            if "role" in node or "kind" in node:
                raise ValueError(f"{key}: Declare uses instead of role and kind.")
            node.update(role=role, kind=kind)
        elif (node.get("role", key), node.get("kind")) != (role, kind):
            raise ValueError(f"{key}: Inconsistent operation binding.")
        if uses == "action":
            action = node.get("action")
            if not isinstance(action, str) or not action.startswith("scripts."):
                raise ValueError(f"{key}: Select a registered scripts.* action.")
        elif "action" in node:
            raise ValueError(f"{key}: Only project actions accept action.")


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
        uses = node.get("uses")
        role = OPERATIONS.get(uses) if isinstance(uses, str) else None
        kind = CAPABILITIES[role][0] if role else node.get("kind")
        advance = "approve" if kind == "human" else "pass"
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
    bind_operations(nodes, keys)
    names = bindings({key: nodes[key] for key in keys})
    policy = graph["publish"]
    if policy["mode"] != "none" and "verify" not in names:
        raise ValueError("Delivering a result requires a declared verification station.")
    if policy["mode"] in ("pull_request", "branch") and "result" not in names:
        raise ValueError("Remote publication needs an explicit handoff.")
    if "result" in names and policy["mode"] == "none":
        raise ValueError("Remove the handoff or select a delivery mode.")
    required = []
    # The traversal numbers the success path before all repair branches.
    primary = True
    graph["limits"].setdefault("clarifications", 10)
    graph["retry_counters"] = {"plan_revisions": "revision"}
    graph["retry_labels"] = {"rework": "Limit for rework reached.", "plan_revisions": "Limit for plan revisions reached.",
                             "clarifications": "Limit for questions reached."}
    for number, key in enumerate(keys, 1):
        node = nodes[key]
        role = node.get("role", key)
        kind, operation, icon, work, parts = CAPABILITIES[role]
        if operation == "handoff" and node["kind"] == "agent" and policy["mode"] == "pull_request":
            kind = "agent"
        if node["kind"] != kind:
            raise ValueError(f"{key}: Invalid job type for {role}.")
        if operation in ("verify_candidate", "check_candidate") and not node.get("checks"):
            raise ValueError(f"{key}: Declare the verification checks explicitly.")
        if (node["next"].get("approve" if kind == "human" else "pass") == "complete" and policy["mode"] != "none"
                and operation not in {"handoff", "review_candidate", "verify_candidate"}):
            raise ValueError("Only a checked candidate can be delivered.")
        if operation == "handoff" and node["next"].get("pass") != "complete":
            raise ValueError("A handoff must finish the line.")
        if operation in {"verify_candidate", "check_candidate", "review_candidate", "handoff"} or (
            required and primary
        ):
            required.append(key)
        if "ci_failed" in node["next"] and (operation != "handoff" or not policy.get("ci")):
            raise ValueError(f"{key}: ci_failed needs the delivery station and publish.ci.")
        advance = "approve" if kind == "human" else "pass"
        if node["next"][advance] in line.TERMINALS:
            primary = False
        retry = {}
        for outcome, target in node["next"].items():
            if outcome == advance or target == "stop":
                continue
            if target == "complete":
                raise ValueError(f"{key}: Only a successful outcome can complete an order.")
            if outcome == "questions" and operation != "review_plan":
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
                    requires_approval="approval" in names and operation not in {
                        "draft_plan", "review_plan", "approve_plan", "decision", "inspect", "forward_values",
                    })
        if operation == "approve_plan":
            node["grants_approval"] = True
        if operation == "review_plan":
            node["ask_human"] = False
    if "verify" in names:
        verified = False
        for key in required:
            operation = nodes[key]["operation"]
            if operation == "verify_candidate":
                verified = True
            if (operation in {"review_candidate", "handoff"} and not verified) or (
                verified and operation == "check_candidate"
            ) or operation in {"build", "build_followup", "draft_plan"}:
                raise ValueError("Verify the final build before review or delivery.")
    if required:
        graph["required_passes"] = required
    graph["resume"] = {}
    if "implement" in names:
        graph["resume"]["implementation"] = names["implement"][0]
    if "verify" in names:
        graph["resume"]["verification"] = next(key for key in keys if nodes[key]["role"] in ("verify", "check"))
    line.validate_graph(graph)
    for gate in names.get("decision", []):
        validate_decision(graph, gate)
    if names.get("decision") and graph.get("integration_workflow"):
        raise ValueError("A compact integration cannot skip project decisions.")
    if graph.get("integration_workflow"):
        from . import integration_line
        if not {"implement", "verify", "result"} <= names.keys():
            raise ValueError("Integration requires a build, verification and handoff.")
        integration_line.resolve(graph)
    return graph


def validate_decision(graph, gate):
    """Protect the successful path after the gate, including work before completion."""
    nodes = graph["stations"]
    protected = {"complete"}
    target = nodes[gate]["next"]["approve"]
    while target not in protected and target not in line.TERMINALS and target != gate:
        protected.add(target)
        target = nodes[target]["next"][nodes[target]["advance"]]
    pending = [graph["start"]]
    seen = set()
    while pending:
        key = pending.pop()
        if key in protected:
            raise ValueError(f"{gate}: A decision cannot be bypassed.")
        if key in seen or key == "stop":
            continue
        seen.add(key)
        for outcome, target in graph["stations"][key]["next"].items():
            if key != gate or outcome != "approve":
                pending.append(target)
