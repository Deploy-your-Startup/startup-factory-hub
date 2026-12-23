"""The delivery form of the designer: offer only choices the existing validators accept, then edit the line."""

from copy import deepcopy

from . import contracts, project_graph, publication, result_routes

MODES = ("pull_request", "branch", "local", "none")
POLICY = ("mode", "target", "draft", "automatic", "planning_documents", "ci", "title_types")
STATION = ("kind", "instructions", "ci_failed")
WRITERS = {"agent": "author_pr", "script": "deliver"}
AGENT_ONLY = ("instructions", "provider_id", "model", "effort", "budget", "agent_turns", "acceptance", "tool_policy", "inputs")


def owner(flow, role):
    return next((key for key, node in flow["stations"].items() if node.get("role", key) == role), None)


def edit(flow, change):
    """Apply the submitted fields. Callers validate the resulting line as a whole."""
    if not change or set(change) - {*POLICY, *STATION, "require_scenarios"}:
        raise ValueError("Invalid delivery settings.")
    policy = flow.setdefault("publish", {})
    for key in POLICY:
        if key not in change:
            continue
        if key in ("ci", "title_types") and change[key] == []:
            policy.pop(key, None)
        else:
            policy[key] = change[key]
    result = owner(flow, "result")
    if set(STATION) & change.keys():
        if result is None:
            raise ValueError("This line has no delivery station. Add one in factory.yaml first.")
        station = flow["stations"][result]
        kind = change.get("kind", station["kind"])
        if kind != station["kind"]:
            if not flow.get("explicit") or not isinstance(kind, str) or kind not in WRITERS:
                raise ValueError("The pull request text can be written by a script or an agent of a complete line.")
            station["kind"] = kind
            if "uses" in station:
                station["uses"] = WRITERS[kind]
            if kind == "script":
                for key in AGENT_ONLY:
                    station.pop(key, None)
        for target, key, value in ((station, "instructions", change.get("instructions")),
                                   (station["next"], "ci_failed", change.get("ci_failed"))):
            if key in change:
                if value:
                    target[key] = value
                else:
                    target.pop(key, None)
        if "ci_failed" not in station["next"] and "ci_failed" in station.get("retry_limits", {}):
            del station["retry_limits"]["ci_failed"]
            if not station["retry_limits"]:
                del station["retry_limits"]
    if flow.get("explicit") and policy.get("mode") != "pull_request" and result and flow["stations"][result]["kind"] == "agent":
        raise ValueError("An agent can only write the text of a pull request. Choose the script for this delivery.")
    if "require_scenarios" in change:
        verify = owner(flow, "verify")
        if change["require_scenarios"] is False:
            if verify is not None:
                flow["stations"][verify].pop("require_scenarios", None)
        elif verify is None:
            raise ValueError("Required scenarios need a final check station.")
        else:
            flow["stations"][verify]["require_scenarios"] = change["require_scenarios"]
    return flow


def fits(flow, change):
    try:
        trial = edit(deepcopy(flow), change)
        policy = publication.validate(trial["publish"])
        if policy["mode"] == "none" and result_routes.configured(trial):
            return False
        if trial.get("explicit"):
            project_graph.compile_graph(trial)
    except ValueError:
        return False
    return True


def without_pull_request(flow, mode):
    """Other modes cannot wait for a pull request or have its text written."""
    change = {"mode": mode, "ci": []}
    if (result := owner(flow, "result")) is not None:
        change["ci_failed"] = None
        if flow.get("explicit") and flow["stations"][result]["kind"] == "agent":
            change["kind"] = "script"
    return change


def view(flow, effective, harness, project):
    """Current choices plus everything this particular line could choose instead."""
    policy = publication.validate(flow.get("publish", {}))
    result, verify = owner(flow, "result"), owner(flow, "verify")
    station = flow["stations"].get(result, {})
    explicit = bool(flow.get("explicit"))
    request = {"mode": "pull_request"}
    waiting = {**request, "automatic": True, "ci": policy.get("ci") or ["Tests"]}
    return {
        **{key: policy.get(key, []) for key in POLICY},
        "station": result,
        "kind": station.get("kind"),
        "instructions": station.get("instructions", ""),
        "ci_failed": station.get("next", {}).get("ci_failed"),
        "require_scenarios": flow["stations"].get(verify, {}).get("require_scenarios", False),
        "options": {
            "mode": [mode for mode in MODES
                     if fits(flow, request if mode == "pull_request" else without_pull_request(flow, mode))],
            "draft": [value for value in (True, False) if fits(flow, {**request, "draft": value})],
            "kind": [kind for kind in WRITERS if explicit and result and fits(flow, {**request, "kind": kind})],
            "ci_failed": [{"id": key, "label": node["label"]} for key, node in flow["stations"].items()
                          if explicit and result and fits(flow, {**waiting, "ci_failed": key})],
            "github": bool(project and publication.github_repo(project)),
            "scenarios_blocked": contracts.scenarios_blocked(effective["stations"], (harness or {}).get("actions", {})),
        },
    }
