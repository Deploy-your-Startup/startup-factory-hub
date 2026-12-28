"""Read-only run diagnosis and restricted process proposals for the Factory agent."""

from collections import Counter
import hashlib
import json

from . import benchmarks, engineer_memory, factories, line_review, requirement_evaluation as evidence, run_insights, store


# The only station settings a proposal may touch.
EDITABLE = {"instructions", "checks"}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def measure(run, sample):
    report = evidence.evaluate(run)
    metrics = sample["metrics"]
    consumption = sample["totals"]
    stations = run_insights.group([sample])["stations"]
    events = run.get("tool_events", [])
    counts = run.get("tool_counts")
    if counts is None and 0 < len(events) < 200:
        counts = Counter(event["decision"] for event in events)
    gated = any(s.get("tool_policy") for s in run["flow"]["stations"].values())
    unresolved = [s["id"] for s in report["scenarios"] if s["rule"]["verdict"] != "linked"]
    models = {k: v.get("model") for k, v in run.get("station_providers", {}).items()}
    models["default"] = run.get("provider", {}).get("model")
    return {
        **metrics,
        "state": run["state"],
        "revision": report["revision"],
        "base": report["facts"]["base_revision"],
        "rule": report["rule"],
        "marked": sum(
            any(ref["kind"] in {"junit-marker", "junit-source"} for ref in scenario["rule"]["evidence"])
            for scenario in report["scenarios"]
        ),
        "assigned": report["counts"]["rule"]["linked"],
        "total": len(report["scenarios"]),
        "unresolved": unresolved,
        "issue": report["issue"] or report["facts"]["evidence_issue"],
        "wait": run.get("human_wait_seconds"),
        "policy_denials": counts.get("deny", 0) if gated and counts is not None else None,
        "owner_denials": counts.get("tool_deny", 0) if gated and counts is not None else None,
        "models": models,
        "harness": fingerprint(run["harness"]) if run.get("harness") else None,
        "configuration": fingerprint(run["flow"]),
        "total_tokens": consumption["total"],
        "api_usd": consumption["api_usd"],
        "reported_usd": consumption["reported_usd"],
        "usage": consumption, "stations": stations,
        "retries": None if sample["missing"] else sum(sum(s["retries"].values()) for s in stations.values()),
        "linked_percent": 100 * report["counts"]["rule"]["linked"] / len(report["scenarios"])
        if report["scenarios"] and not report["issue"] and not report["facts"]["evidence_issue"] else None,
    }


def attempt_history(run):
    """Follow only recorded predecessors within this project, factory and order."""
    seen, stops = set(), Counter()
    decisions = 0
    current = run
    while True:
        seen.add(current["id"])
        if current["state"] == "stopped":
            stops[current["stage"]] += 1
        events = current.get("human_events")
        decisions = decisions + len(events) if decisions is not None and isinstance(events, list) else None
        key = current.get("parent_run_id")
        if not isinstance(key, str) or not evidence.KEY.fullmatch(key) or key in seen:
            break
        parent = evidence.record("runs", key)
        if (not parent or parent.get("id") != key or parent.get("project_id") != run["project_id"]
                or factories.for_run(parent) != factories.for_run(run)
                or parent.get("order_id", key) != run.get("order_id", run["id"])):
            break
        current = parent
    return {"attempts": len(seen), "stops": dict(stops), "decisions": decisions, "partial": bool(key)}


def diagnose(run_id):
    run = evidence.require_run(run_id, allow_stopped=True)
    sample, rows, order, versions = run_insights.history(run, run_insights.visits(run), fingerprint)
    current = measure(run, sample)
    previous = None
    trial = run.get("engineer_source")
    baseline = trial or run.get("parent_run_id")
    parent = evidence.record("runs", baseline) if baseline and evidence.KEY.fullmatch(baseline) else None
    if (parent and (parent["state"] == "completed" or (trial and parent["state"] == "stopped")) and parent["id"] != run_id
            and factories.for_run(parent) == factories.for_run(run)
            and parent["project_id"] == run["project_id"]
            and (trial or factories.order_id(parent) == factories.order_id(run))
            and current["base"] and parent.get("base_sha") == current["base"]
            and run.get("approval_digest") and (trial or parent.get("approval_digest") == run["approval_digest"])
            and parent.get("task") == run.get("task") and parent.get("flow", {}).get("storage") != "records"):
        candidate = measure(parent, run_insights.sample(parent, run_insights.visits(parent)))
        if trial or (not candidate["issue"] and not current["issue"] and candidate["total"]
                and candidate["total"] == current["total"] and candidate["entry"] == current["entry"]):
            previous = candidate
    history = attempt_history(run)
    findings = []
    if run["state"] == "stopped":
        station = run["flow"]["stations"].get(run["stage"], {})
        failure = run.get("previous") or {}
        if failure.get("error_kind") == "turn_limit":
            limit = station.get("agent_turns", run["flow"]["limits"].get("agent_turns"))
            calls = f" ({limit} model calls)" if type(limit) is int else ""
            findings.extend([
                f'{run["stage"]} reached its turn limit{calls}.',
                "Review the saved diff against the approved plan. Group related edits and reserve the last "
                "calls for focused checks and the handoff. Compare a separate trial at the same limit.",
            ])
        else:
            findings.append(f'Inspect the last outcome at {run["stage"]} and its exit conditions before retrying.')

    for stage, count in history["stops"].items():
        if count > 1:
            findings.append(f"Inspect {stage} before retrying. {count} attempts stopped there.")
    if current["issue"] or not current["total"]:
        findings.append("Recover missing plan or check evidence before judging coverage.")
    if current["unresolved"] and run["state"] == "completed":
        findings.append("Check missing test references and assertions for the unresolved scenarios.")
    if current["policy_denials"] or current["owner_denials"]:
        findings.append("Inspect denied requests and document available actions without broadening access.")
    for failure in run.get("ci_failures", []):
        findings.append("GitHub CI failed although this line's checks and review passed: "
                        + ("; ".join(failure["problems"]) or "see the pull request") + ". Propose the missing check.")
    if current["rework"]:
        findings.append("Trace rework to the first missed requirement and propose an earlier check.")
    benchmark = benchmarks.report(run, current, previous, parent, rows, measure)
    version = versions.get(current["configuration"], {})
    for stage, count in version.get("stops", {}).items():
        if count > 1 and history["stops"].get(stage, 0) < 2:
            findings.append(f"Review {stage} across this line version. {count} attempts stopped there.")
    if current["usage"]["measured"] < current["usage"]["calls"]:
        findings.append("Token measurements are incomplete. Do not infer savings from partial totals.")
    for stage, station_data in current["stations"].items():
        if station_data["retries"]:
            findings.append(f"Review {stage} retries and the cost of resumed work before changing limits.")
    for name, criterion in benchmark["current"].items():
        if criterion["pass"] is False and name != "completed":
            findings.append(f"Benchmark missed {name}. Check the responsible station and compare a trial.")
    if not findings:
        findings.append("Check whether assigned assertions cover negative cases before proposing any change.")
    review = line_review.summarize(rows)
    if line_review.eligible(run):
        review["available"] = bool(review["rules"] or review["turn_limits"])
        review["scheduled"] = store.get("line_reviews", line_review.key(run))
    return {"line_review": review, "history": history, "current": current, "previous": previous, "findings": findings,
            "memory": engineer_memory.recall(run),
            "trial": bool(trial), "order": order, "versions": versions, "benchmark": benchmark}


def validate(answer, before, existing_checks):
    """Allow additive verification and instruction patches, never general YAML replacement."""
    if any(answer.get(k) is not None for k in ("factory", "configuration")):
        raise ValueError("Factory Engineer requires a narrow patch. Keep the existing line and approvals.")
    if answer.get("line_changes") not in (None, {"second_review": True}):
        raise ValueError("Only enabling a second review is supported.")
    edits = answer.get("additional_checks")
    if edits is not None and (not isinstance(edits, list) or edits[:len(existing_checks)] != existing_checks):
        raise ValueError("Keep the existing check stations and their order.")
    patch = answer.get("patch") if answer.get("patch") is not None else {}
    if not isinstance(patch, dict) or set(patch) - {"stations", "interface_additions"}:
        raise ValueError("Only station instructions, additional checks and interface actions are supported.")
    extra = patch.get("interface_additions", {})
    if not isinstance(extra, dict) or set(extra) - {"actions"}:
        raise ValueError("Only named actions can be added to the interface.")
    stations = patch.get("stations", {})
    if not isinstance(stations, dict):
        raise ValueError("Expected station patches.")
    for key, edits in stations.items():
        if not isinstance(edits, dict) or set(edits) - EDITABLE:
            raise ValueError("Keep the existing tools, budgets, models and permissions.")
        if "checks" in edits:
            checks = edits["checks"]
            old = before["stations"].get(key, {}).get("checks", [])
            if not isinstance(checks, list) or checks[:len(old)] != old:
                raise ValueError("Keep every existing check in order.")


def bind_trial(run, source_id, proposal_id=None):
    """Keep the original input, with fresh plan approval and no remote delivery."""
    source = evidence.require_run(source_id, allow_stopped=True)
    if (factories.for_run(source) != factories.for_run(run)
            or any(source.get(k) != run[k] for k in ("project_id", "task", "base_sha"))
            or source.get("run_inputs") or source.get("workflow_route")):
        raise ValueError("An Engineer trial needs the original task and Git base of a standalone run.")
    run["engineer_source"] = source_id
    run["engineer_proposal"] = proposal_id
    policy = run["flow"]["publish"]
    if policy["mode"] != "none":
        policy.update(mode="local", automatic=False, on_accept="record", on_reject="record", preview_resource="")
