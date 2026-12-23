"""Cross-order findings from terminal receipts. No provider, Git write or trial."""

from collections import Counter, defaultdict
from hashlib import sha256

from . import core, factories, requirement_evaluation as evidence, run_insights, store

INTERVAL = 10
RULES = {
    "planning": {
        "specify": "On revision, preserve confirmed decisions and scenario IDs. Address each open review finding "
                   "with the changed case and its observable check. Ask the owner only about unresolved choices.",
        "plan_review": "Report all blocking gaps together with stable finding IDs and the affected acceptance cases. "
                       "On revision, mark each previous finding resolved or open. Preserve approved scope. "
                       "If the same decision still blocks a second revision, return questions with one concrete "
                       "owner choice. Never pass an unresolved blocker.",
    },
    "repair": {
        "implement": "Before handoff, check the diff against each approved case, including denied access and "
                     "empty states where relevant. Check that the mapped test asserts the observable outcome. "
                     "For each prior finding identify the correction and its regression test. Distinguish checks "
                     "actually run from pending checks.",
        "review": "For each requested revision identify the affected case, the observed mismatch and the "
                  "smallest check that exposes it. Verify prior fixes against the current revision.",
    },
    "turns": {
        "implement": "Start from the approved scope and existing diff. Batch related reads and edits. "
                     "Reserve the final calls for focused checks and handoff. Report unfinished work honestly.",
    },
}


def eligible(run):
    return (run and run.get("state") in {"completed", "stopped"} and not run.get("engineer_source")
            and not run.get("example") and run.get("flow", {}).get("storage") != "records"
            and run.get("project_id") and not run.get("run_inputs") and not run.get("workflow_route"))


def key(run):
    # Findings of one line must not shape instructions in another. The feature key stays stable.
    line = core.workflow_of(run)
    suffix = "" if line == "feature" else ":" + line
    return sha256(f'{factories.for_run(run)}:{run["project_id"]}{suffix}'.encode()).hexdigest()


def summarize(rows):
    orders, successes, planning, repair = set(), set(), set(), set()
    outcomes = Counter()
    limits = defaultdict(set)
    completed = clean = 0
    red_ci = set()
    for row in rows:
        run = row["run"]
        if not eligible(run):
            continue
        order = run.get("order_id") or run["id"]
        orders.add(order)
        stations = run["flow"]["stations"]
        if run["state"] == "completed":
            successes.add(order)
            completed += 1
            clean += run.get("rework") == 0
        if run.get("ci_failures"):
            outcomes["ci_failures"] += len(run["ci_failures"])
            red_ci.add(order)
        for step in row["steps"]:
            stage = step["stage"]
            role = stations.get(stage, {}).get("role", stage)
            status = (step.get("result") or {}).get("status")
            if role == "review" and status == "revise":
                outcomes["review_revisions"] += 1
                repair.add(order)
            if role == "verify" and status == "failed":
                outcomes["failed_checks"] += 1
                repair.add(order)
        stage = run.get("stage")
        station = stations.get(stage, {})
        previous = run.get("previous") or {}
        if run["state"] == "stopped":
            if station.get("role", stage) == "plan_review" and previous.get("status") == "revise":
                outcomes["plan_stops"] += 1
                planning.add(order)
            if station.get("role", stage) == "implement" and previous.get("error_kind") == "turn_limit":
                limit = station.get("agent_turns", run["flow"].get("limits", {}).get("agent_turns"))
                if type(limit) is int:
                    limits[str(limit)].add(order)
    findings = []
    rules = []
    if len(planning) >= 2:
        rules.append("planning")
        findings.append(f'{outcomes["plan_stops"]} planning stops across {len(planning)} orders. '
                        'Track unresolved findings between revisions.')
    if len(repair) >= 2:
        rules.append("repair")
        findings.append(f'{outcomes["review_revisions"]} review revisions and {outcomes["failed_checks"]} failed '
                        f'checks across {len(repair)} orders. Check acceptance cases before handoff.')
    if len(red_ci) >= 2:
        findings.append(f'{outcomes["ci_failures"]} red GitHub CI results after passing checks and reviews across '
                        f'{len(red_ci)} orders. Add the missing checks to this line.')
    for limit, affected in limits.items():
        if len(affected) >= 2:
            findings.append(f'{len(affected)} orders reached the implementation limit of {limit} calls. '
                            'Compare the active limit before proposing a change.')
    return dict(orders=len(orders), successful=len(successes), completed=completed, clean=clean,
                rules=rules, findings=findings, turn_limits=[k for k, v in limits.items() if len(v) >= 2])


def proposal(summary, flow):
    """Only append instructions to existing agents. Never raise execution limits."""
    patch = {}
    for name, station in flow["stations"].items():
        if station["kind"] != "agent":
            continue
        role = station.get("role", name)
        limit = station.get("agent_turns", flow.get("limits", {}).get("agent_turns"))
        rules = summary["rules"] + (["turns"] if str(limit) in summary["turn_limits"] else [])
        original = station.get("instructions", "")
        text = original
        for rule in rules:
            addition = RULES[rule].get(role)
            if addition and addition not in text:
                text = (text + "\n\n" + addition).strip()
        if text != original:
            patch[name] = {"instructions": text}
    if not patch:
        raise ValueError("No recurring finding warrants a new instruction for this line.")
    reply = (f'Across {summary["orders"]} orders, {summary["successful"]} reached completion. '
             + " ".join(summary["findings"]) +
             " Compare planning stops, review revisions and failed checks on the same task and base. "
             "Historical line versions can differ. This draft changes instructions only.")
    return {"reply": reply, "patch": {"stations": patch}}


def scheduled():
    """Windmill owns the timer. Refresh once per ten distinct orders in each connected project."""
    groups = defaultdict(list)
    with store.connection_pool():
        for ident in store.resource_keys("runs"):
            run = evidence.record("runs", ident)
            if eligible(run) and run["id"] == ident:
                groups[key(run)].append(run)
        updated = 0
        for identity, runs in groups.items():
            orders = {r.get("order_id") or r["id"] for r in runs}
            batch = len(orders) // INTERVAL
            if not batch or (store.get("line_reviews", identity) or {}).get("batch", 0) >= batch:
                continue
            factory = evidence.record("factories", factories.for_run(runs[0]))
            if not factory or factory.get("project_id") != runs[0]["project_id"]:
                continue
            report = summarize({"run": r, "steps": run_insights.visits(r)} for r in runs)
            store.put("line_reviews", identity, dict(report, batch=batch))
            updated += 1
    return {"updated": updated}
