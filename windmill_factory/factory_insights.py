"""What the owner and Factory Engineer need to improve a line. Local receipts only, no model call."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

from . import core, factories, line_review, run_insights

HUMAN_STOPS = {"Stopped by a human.", "Vom Menschen gestoppt."}
FINAL = {"completed", "stopped"}
TOKENS = ("input", "cached", "output", "reasoning")
LISTED = 10


def fingerprint(flow):
    return sha256(json.dumps(flow, sort_keys=True).encode()).hexdigest()[:8]


def order_key(run):
    return run.get("order_id") or run["id"]


def in_period(runs, days, now):
    """Select whole orders by their first attempt, so retries never lose their earlier cost."""
    if days is None:
        return runs
    first = {}
    for run in runs:
        key = order_key(run)
        first[key] = min(first.get(key, float("inf")), run.get("created", 0))
    return [run for run in runs if first[order_key(run)] >= now - days * 86400]


def stop_reason(run):
    """Prefer recorded codes. A stop without a known cause stays 'other'."""
    if run.get("error") in HUMAN_STOPS:
        return "human"
    previous = run.get("previous") or {}
    if previous.get("error_kind") == "turn_limit":
        return "turn_limit"
    if previous.get("error_kind") == "timeout":
        return "timeout"
    code = (run.get("failure") or {}).get("code")
    if code:
        return code
    flow = run.get("flow") or {}
    role = (flow.get("stations", {}).get(run.get("stage")) or {}).get("role", run.get("stage"))
    if role == "plan_review" and previous.get("status") == "revise":
        return "plan_revisions"
    limit = flow.get("limits", {}).get("rework")
    if (previous.get("status") in {"revise", "failed"} and role in {"review", "verify"}
            and type(limit) is int and (run.get("rework") or 0) >= limit):
        return "rework_limit"
    return "other"


def consumption(calls):
    """Known totals with their coverage. Unknown usage must never look like zero."""
    measured = [c for c in calls if "total" in c]
    priced = [c["api_usd"] for c in measured if "api_usd" in c]
    return {
        "calls": len(calls), "measured": len(measured), "priced": len(priced),
        "tokens": sum(c["total"] for c in measured) if measured else None,
        "api_usd": sum(priced) if priced else None,
        **{key: sum(c.get(key, 0) for c in measured) if measured else None for key in TOKENS},
    }


def samples(runs, steps):
    visits = defaultdict(dict)
    for step in steps:
        visits[step["run_id"]][step["id"]] = step
    rows = []
    for run in runs:
        flow = run.get("flow") or {}
        if flow.get("storage") == "records" or run.get("example"):
            continue
        own = visits[run["id"]]
        history = [own[key] for key in dict.fromkeys(run.get("history", [])) if key in own]
        rows.append(run_insights.sample(run | {"flow": {"stations": {}} | flow}, history))
    return rows


def complete_total(attempts):
    return run_insights.complete([a["totals"]["total"] for a in attempts])


def summarize_order(key, attempts):
    attempts = sorted(attempts, key=lambda a: a["run"].get("created", 0))
    first, last = attempts[0]["run"], attempts[-1]["run"]
    states = {a["run"]["state"] for a in attempts}
    outcome = "delivered" if "completed" in states else "stopped" if states <= FINAL else "open"
    return {
        "id": key, "run_id": last["id"], "factory_id": factories.for_run(last),
        "title": (first.get("task") or "").strip().split("\n", 1)[0][:120],
        "created": first.get("created", 0), "outcome": outcome, "attempts": len(attempts),
        "first_try": first["state"] == "completed" and attempts[0]["metrics"]["rework"] == 0,
        "usage": consumption([c for a in attempts for c in a["calls"]]),
        "total": complete_total(attempts),
    }


def outcomes(orders):
    closed = [o for o in orders if o["outcome"] != "open"]
    delivered = [o for o in closed if o["outcome"] == "delivered"]
    totals = [o["total"] for o in delivered if o["total"] is not None]
    return {
        "orders": len(orders), "closed": len(closed), "delivered": len(delivered),
        "first_try": sum(o["first_try"] for o in closed),
        "attempts": sum(o["attempts"] for o in closed),
        "tokens_per_delivery": {"mean": sum(totals) / len(totals) if totals else None, "samples": len(totals)},
    }


def week(timestamp):
    day = datetime.fromtimestamp(timestamp, timezone.utc).date()
    return (day - timedelta(days=day.weekday())).isoformat()


def stop_table(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["run"]["state"] == "stopped":
            groups[row["run"].get("stage", "unknown"), stop_reason(row["run"])].append(row)
    result = []
    for (stage, reason), stopped in groups.items():
        latest = max(stopped, key=lambda r: r["run"].get("created", 0))["run"]
        station = (latest.get("flow") or {}).get("stations", {}).get(stage) or {}
        result.append({
            "stage": stage, "label": station.get("label") or stage, "reason": reason, "attempts": len(stopped),
            "orders": len({order_key(r["run"]) for r in stopped}), "run_id": latest["id"],
            "usage": consumption([c for r in stopped for c in r["calls"]]),
        })
    return sorted(result, key=lambda r: (-r["attempts"], r["stage"], r["reason"]))


def station_table(rows):
    details = run_insights.group(rows)["stations"]
    calls, labels = defaultdict(list), {}
    for row in sorted(rows, key=lambda r: r["run"].get("created", 0)):
        for call in row["calls"]:
            calls[call["stage"]].append(call)
        for stage, station in row["run"]["flow"]["stations"].items():
            labels[stage] = station.get("label") or stage
    result = [{
        "id": stage, "label": labels.get(stage, stage), "usage": consumption(calls[stage]),
        **{key: item[key] for key in ("attempts", "first_pass", "visits", "problems", "retries")},
    } for stage, item in details.items() if calls[stage]]
    return sorted(result, key=lambda r: -(r["usage"]["tokens"] or 0))


def model_table(rows):
    calls = defaultdict(list)
    for row in rows:
        for call in row["calls"]:
            calls[call.get("reported_model") or call["model"]].append(call)
    return sorted(({"model": model, "usage": consumption(items)} for model, items in calls.items()),
                  key=lambda r: -(r["usage"]["tokens"] or 0))


def version_table(rows):
    """A changed line only compounds if later attempts do better. Show both sides of each change."""
    groups = defaultdict(list)
    for row in rows:
        run = row["run"]
        if run["state"] in FINAL:
            groups[factories.for_run(run), core.workflow_of(run), fingerprint(run["flow"])].append(row)
    result = []
    for (factory, line, version), items in groups.items():
        totals = [r["totals"]["total"] for r in items if r["totals"]["total"] is not None]
        result.append({
            "factory_id": factory, "line": line, "version": version,
            "since": min(r["run"].get("created", 0) for r in items), "attempts": len(items),
            "completed": sum(r["run"]["state"] == "completed" for r in items),
            "clean": sum(r["run"]["state"] == "completed" and r["metrics"]["rework"] == 0 for r in items),
            "tokens": {"mean": sum(totals) / len(totals) if totals else None, "samples": len(totals)},
        })
    return sorted(result, key=lambda r: -r["since"])[:LISTED]


def recurring(rows):
    """Reuse Factory Engineer's cross-order rules, separately for each line it may change."""
    groups = defaultdict(list)
    for row in rows:
        if line_review.eligible(row["run"]):
            groups[line_review.key(row["run"])].append(row)
    result = []
    for items in groups.values():
        latest = max(items, key=lambda r: r["run"].get("created", 0))["run"]
        for finding in line_review.summarize(items)["findings"]:
            result.append({"factory_id": factories.for_run(latest), "line": core.workflow_of(latest),
                           "run_id": latest["id"], "text": finding})
    return result


def report(runs, steps):
    every = samples(runs, steps)
    trials = [r for r in every if r["run"].get("engineer_source")]
    rows = [r for r in every if not r["run"].get("engineer_source")]
    grouped = defaultdict(list)
    for row in rows:
        grouped[order_key(row["run"])].append(row)
    orders = [summarize_order(key, attempts) for key, attempts in grouped.items()]
    weeks = defaultdict(list)
    for order in orders:
        weeks[week(order["created"])].append(order)
    calls = [c for r in rows for c in r["calls"]]
    return {
        **outcomes(orders),
        "usage": consumption(calls),
        "stopped_usage": consumption([c for r in rows if r["run"]["state"] == "stopped" for c in r["calls"]]),
        "trials": {"attempts": len(trials), "usage": consumption([c for r in trials for c in r["calls"]])},
        "stops": stop_table(rows), "stations": station_table(rows), "models": model_table(rows),
        "versions": version_table(rows), "findings": recurring(rows),
        "weeks": [{"week": key, **outcomes(items), "usage": consumption(
            [c for o in items for a in grouped[o["id"]] for c in a["calls"]])}
            for key, items in sorted(weeks.items())],
        "costly_orders": sorted((o for o in orders if o["usage"]["tokens"]),
                                key=lambda o: -o["usage"]["tokens"])[:LISTED],
    }
