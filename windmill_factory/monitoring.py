"""Measured statistics; missing historical evidence is excluded, never replaced with zero."""

import math
import time
from collections import Counter, defaultdict


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def elapsed(start, end):
    return end - start if number(start) and number(end) and end >= start else None


def metric(values):
    values = [v for v in values if number(v)]
    return {"mean": sum(values) / len(values) if values else None, "samples": len(values)}


def role(run, key):
    return ((run.get("flow") or {}).get("stations", {}).get(key) or {}).get("role", key)


def attempt_metrics(run, visits):
    terminal = [
        step["finished"] for step in visits
        if role(run, step["stage"]) == "result"
        and (step.get("result") or {}).get("status") == "pass"
        and number(step.get("finished"))
    ]
    return {
        "id": run["id"],
        "state": run["state"],
        "duration": elapsed(run.get("created"), max(terminal, default=run.get("finished")))
        if run["state"] == "completed" else None,
        "rework": run.get("rework") if number(run.get("rework")) else None,
        "interventions": human_count(run, visits),
        "entry": "verification" if run.get("resume_verify") else
        "implementation" if run.get("resume_implementation") else "start",
    }


def comparisons(runs, steps):
    """Compare only recorded predecessor links within one factory and order."""
    from windmill_factory.factories import for_run

    by_id = {run["id"]: run for run in runs}
    groups = defaultdict(list)
    for step in steps:
        groups[step["run_id"]].append(step)
    pairs = []
    for run in sorted(runs, key=lambda r: (r.get("created", 0), r["id"]), reverse=True):
        prior = by_id.get(run.get("parent_run_id"))
        if not prior or prior is run:
            continue
        if for_run(prior) != for_run(run):
            continue
        if root_order(prior, by_id) != root_order(run, by_id):
            continue
        if any((r.get("flow") or {}).get("storage") == "records" for r in (run, prior)):
            continue
        pairs.append({
            "before": attempt_metrics(prior, groups[prior["id"]]),
            "after": attempt_metrics(run, groups[run["id"]]),
            "same_base": bool(run.get("base_sha")) and run["base_sha"] == prior.get("base_sha"),
        })
    return pairs


def human_count(run, steps):
    if run.get("metrics_version") == 1:
        return len(run["human_events"]) if isinstance(run.get("human_events"), list) else None
    replies = [
        m
        for m in run.get("messages", [])
        if m.get("role") == "user" and not m.get("inherited_from") and number(m.get("time"))
    ]
    decisions = [
        m
        for m in run.get("messages", [])
        if role(run, m.get("station")) == "approval" and m.get("digest") and number(m.get("time"))
    ]
    questions = sum((s.get("result") or {}).get("status") == "questions" for s in steps)
    if questions > len(replies) or not decisions:
        return None
    return len(replies) + len(decisions)


def root_order(run, by_id):
    seen = set()
    while not run.get("order_id") and run.get("parent_run_id") in by_id and run["id"] not in seen:
        seen.add(run["id"])
        run = by_id[run["parent_run_id"]]
    return run.get("order_id", run["id"])


def summarize(runs, steps, labels):
    by_id = {r["id"]: r for r in runs}
    groups = defaultdict(list)
    for step in steps:
        if step["run_id"] in by_id:
            groups[step["run_id"]].append(step)
    counts = Counter(r["state"] for r in runs)
    successful = [r for r in runs if r["state"] == "completed"]
    lead_times, interventions, waits = [], [], []
    for run in successful:
        visits = groups[run["id"]]
        metrics = attempt_metrics(run, visits)
        lead_times.append(metrics["duration"])
        interventions.append(metrics["interventions"])
        waits.append(run.get("human_wait_seconds") if run.get("metrics_version") == 1 else None)
    # A project's pinned stations can differ from today's line. Extend only this
    # selection so the portfolio summary cannot add rows to an unrelated hall.
    labels = labels.copy()
    for run in runs:
        for key, station in (run.get("flow") or {}).get("stations", {}).items():
            labels.setdefault(key, station.get("label") or key)
    stages = []
    for stage, label in labels.items():
        visits = [s for group in groups.values() for s in group if s["stage"] == stage]
        stages.append(
            {
                "id": stage,
                "label": label,
                "visits": len(visits),
                "duration": metric([elapsed(s.get("started"), s.get("finished")) for s in visits]),
                "queue": metric([elapsed(s.get("created"), s.get("started")) for s in visits]),
                "failures": sum(
                    s.get("state") == "failed" or (s.get("result") or {}).get("status") == "failed"
                    for s in visits
                ),
                "revisions": sum((s.get("result") or {}).get("status") == "revise" for s in visits),
            }
        )
    closed = counts["completed"] + counts["stopped"]
    return {
        "orders": len({root_order(r, by_id) for r in runs}),
        "attempts": len(runs),
        "completed": counts["completed"],
        "stopped": counts["stopped"],
        "working": counts["queued"] + counts["running"],
        "waiting": counts["needs_input"] + counts["awaiting_approval"] + counts["budget_paused"],
        "success_rate": counts["completed"] / closed if closed else None,
        "lead_time": metric(lead_times),
        "human_interventions": metric(interventions),
        "human_wait": metric(waits),
        "processes": stages,
    }


def report(factory_id=None, days=None):
    from windmill_factory import core, factories, factory_config, factory_insights
    import yaml

    if factory_id:
        factories.require(factory_id)
    all_factories = core.all_items("factories")
    runs = factory_insights.in_period(core.all_items("runs"), days, time.time())
    steps = core.all_items("steps")
    chosen = [f for f in all_factories if not factory_id or f["id"] == factory_id]
    ids = {f["id"] for f in chosen}
    selected_runs = [r for r in runs if factories.for_run(r) in ids]
    flow = yaml.safe_load(factory_config.read(factory_id)["content"])
    labels = {key: value["label"] for key, value in flow["stations"].items()}
    return {
        "factory_id": factory_id,
        "days": days,
        "insights": factory_insights.report(selected_runs, steps),
        "summary": summarize(selected_runs, steps, labels),
        "comparisons": comparisons(selected_runs, steps),
        "factories": [
            {
                "id": f["id"],
                "name": f["name"],
                **summarize([r for r in runs if factories.for_run(r) == f["id"]], steps, labels),
            }
            for f in chosen
        ],
        "definitions": {
            "period": "A period contains the orders whose first attempt started in it, with all their attempts.",
            "tokens": "Input plus output tokens of recorded model calls. Cached input is part of the input. Calls without a usage receipt are counted as unmeasured, never as zero.",
            "cost": "Estimated API price in US dollars from the price list saved with each run. Subscriptions can cost less. Compute and review time are not included.",
            "delivery": "Delivered means the line completed. Tokens per delivered order include its failed attempts and use only fully measured orders. Merge, deployment and live use are not tracked here yet.",
            "versions": "A line version is one exact configuration. Different orders ran on each version, so a difference is a reason for a trial on the same task, not proof.",
            "lead_time": "From receiving the order to the result branch, or to completion without delivery, including queue and human waiting time. Successful attempts only.",
            "process": "Execution time of completed station visits; queue and human waiting time are not included.",
            "human": "Answers, approvals and change requests per successful attempt. Answers carried over from earlier attempts are not counted again.",
            "coverage": "Missing historical measurements are left out. n shows the number of available measurements. An order can have several attempts; the metrics compare attempts.",
        },
    }
