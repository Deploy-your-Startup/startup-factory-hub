"""Aggregate immutable visit receipts without opening sessions or resolving secrets."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from . import benchmarks, core, factories, monitoring, requirement_evaluation as evidence, store, usage


def visits(run):
    result = []
    for key in dict.fromkeys(run.get("history", [])):
        if not isinstance(key, str) or not evidence.KEY.fullmatch(key):
            continue
        visit = evidence.record("steps", key)
        if visit and visit.get("id") == key and visit.get("run_id") == run["id"]:
            result.append(visit)
    return result


def complete(values):
    return sum(values) if values and None not in values else None


def consumption(calls):
    return {
        "calls": len(calls),
        "measured": sum("total" in c for c in calls),
        "known_tokens": sum(c.get("total", 0) for c in calls),
        "seconds": complete([c.get("seconds") for c in calls]),
        **{key: complete([c.get(key) for c in calls]) for key in ("total", "api_usd", "reported_usd")},
    }


def station_summary(steps, calls):
    reasons, problems, outcomes = Counter(), Counter(), Counter()
    first = {}
    for step in steps:
        first.setdefault(step["run_id"], step)
        result = step.get("result") or {}
        outcomes[result.get("status", "unknown")] += 1
        reason = step.get("failure_code") or result.get("error_kind")
        if reason:
            problems[reason] += 1
        retry = step.get("recovery") or {}
        if retry.get("reason"):
            reasons[retry["reason"]] += 1
        if step.get("redeliveries"):
            reasons["worker_redelivery"] += step["redeliveries"]
    return {
        **consumption(calls),
        "attempts": len(first),
        "first_pass": sum((s.get("result") or {}).get("status") == "pass" for s in first.values()),
        "visit_seconds": complete([monitoring.elapsed(s.get("started"), s.get("finished")) for s in steps]),
        "visits": len(steps), "outcomes": dict(outcomes), "problems": dict(problems),
        "retries": dict(reasons),
        "retry_wait": sum(max(0, r["started"] - r["queued"]) for s in steps
                          if (r := s.get("recovery")) and "started" in r and "queued" in r),
        "continuation": consumption([c for c in calls if c.get("retry_reason")]),
        "requested": dict(Counter(c.get("requested_model", "unknown") for c in calls)),
        "reported": dict(Counter(c.get("reported_model", "unknown") for c in calls)),
        "legacy_models": dict(Counter(c["model"] for c in calls if "requested_model" not in c)),
        "call_issues": dict(Counter(c.get("failure") or c.get("usage_issue") or c["state"]
                                    for c in calls if c["state"] != "done" or "total" not in c)),
    }


def sample(run, steps):
    # Older visits can have call receipts but no price snapshot. Never reprice them.
    report = usage.report(core.DATA, run if run.get("pricing") else dict(run, pricing=usage.CATALOG), steps)
    calls = report["calls"]
    totals = consumption(calls)
    missing = len(steps) != len(set(run.get("history", [])))
    seen = {c["step"] for c in calls}
    if missing or any(s["id"] not in seen and run["flow"]["stations"].get(
            s["stage"], {}).get("kind") == "agent" for s in steps):
        totals.update(total=None, api_usd=None, reported_usd=None)
    return dict(run=run, steps=steps, calls=calls, totals=totals, missing=missing,
                metrics=monitoring.attempt_metrics(run, steps))


def group(rows):
    by_stage, calls = defaultdict(list), defaultdict(list)
    stops = Counter()
    for row in rows:
        run = row["run"]
        if run["state"] == "stopped":
            stops[run.get("stage", "unknown")] += 1
        for step in row["steps"]:
            by_stage[step["stage"]].append(step)
        for call in row["calls"]:
            calls[call["stage"]].append(call)
    initial = [r for r in rows if not r["run"].get("parent_run_id") and r["metrics"]["rework"] is not None]
    orders = defaultdict(list)
    for row in rows:
        item = row["run"]
        orders[item.get("order_id") or item["id"]].append(row)
    successful = [attempts for attempts in orders.values()
                  if any(a["run"]["state"] == "completed" for a in attempts)
                  and all(not a["run"].get("parent_run_id") or a["run"]["parent_run_id"] in
                          {x["run"]["id"] for x in attempts} for a in attempts)]
    per_success = {key: monitoring.metric([complete([a["totals"][key] for a in attempts])
                                           for attempts in successful])
                   for key in ("total", "api_usd", "reported_usd")}
    return {
        "per_success": per_success, "successful_orders": len(successful),
        "attempts": len(rows), "completed": sum(r["run"]["state"] == "completed" for r in rows),
        "first_attempts": len(initial),
        "first_pass": sum(r["run"]["state"] == "completed" and r["metrics"]["rework"] == 0 for r in initial),
        "stops": dict(stops), "missing_visits": any(r["missing"] for r in rows),
        "stations": {stage: station_summary(steps, calls[stage]) for stage, steps in by_stage.items()},
        **{key: complete([r["totals"][key] for r in rows])
           for key in ("calls", "measured", "known_tokens", "total", "api_usd", "reported_usd", "seconds")},
        **{key: complete([r["metrics"][key] for r in rows]) for key in ("rework", "interventions")},
    }


def history(run, steps, fingerprint):
    """Use native resource filtering and recheck ownership even on older servers."""
    def read(key):
        if not evidence.KEY.fullmatch(key) or key == run["id"]:
            return
        other = evidence.record("runs", key)
        if (other and other.get("id") == key and other.get("project_id") == run["project_id"]
                and factories.for_run(other) == factories.for_run(run)
                and core.workflow_of(other) == core.workflow_of(run)
                and other.get("state") in {"stopped", "completed"}
                and other.get("flow", {}).get("storage") != "records"
                and bool(other.get("example")) == bool(run.get("example"))):
            return sample(other, visits(other))

    current = sample(run, steps)
    with store.connection_pool(), ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(copy_context().run, read, key)
                for key in store.resource_keys("runs", {"project_id": run["project_id"]})]
        rows = [current] + [row for job in jobs if (row := job.result())]
    versions = defaultdict(list)
    order = []
    for row in rows:
        item = row["run"]
        if (item.get("order_id") or item["id"]) == (run.get("order_id") or run["id"]):
            order.append(row)
        if not item.get("engineer_source"):
            versions[fingerprint(item["flow"])].append(row)
    return current, rows, group(order), {
        key: dict(group(items), scores=benchmarks.version_scores(items)) for key, items in versions.items()
    }
