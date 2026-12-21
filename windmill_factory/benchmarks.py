"""Deterministic, advisory scoring. Only the owner starts an Engineer trial."""

import re

LIMITS = {"max_rework": "rework", "max_tokens": "total_tokens", "max_seconds": "duration",
          "max_retries": "retries", "max_interventions": "interventions", "min_linked_percent": "linked_percent"}


def validate(policy):
    if not isinstance(policy, dict) or set(policy) - {"tasks", "scorers"}:
        raise ValueError("A benchmark accepts tasks and scorers only.")
    rules = policy.get("scorers")
    if not isinstance(rules, dict) or not rules or rules.keys() - LIMITS.keys():
        raise ValueError("Choose supported benchmark scorers.")
    for key, threshold in rules.items():
        if type(threshold) is not int or not 0 <= threshold <= (100 if key == "min_linked_percent" else 10**12):
            raise ValueError("Invalid benchmark threshold.")
    tasks = policy.get("tasks", {})
    if not isinstance(tasks, dict) or len(tasks) > 20 or any(
        not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,47}", name)
        or not isinstance(task, str) or not task.strip() or len(task) > 4096 for name, task in tasks.items()
    ) or len(set(tasks.values())) != len(tasks):
        raise ValueError("Use up to 20 distinct benchmark tasks with short names.")


def score(metrics, rules):
    result = {"completed": {"value": metrics["state"], "pass": metrics["state"] == "completed"}}
    for key, threshold in rules.items():
        value = metrics[LIMITS[key]]
        passed = None if value is None else value >= threshold if key.startswith("min_") else value <= threshold
        result[key] = {"value": value, "threshold": threshold, "pass": passed}
    return result


def version_scores(rows):
    """Compare measured attempts with their own frozen thresholds, excluding unavailable evidence."""
    rules = rows[0]["run"]["flow"].get("benchmark", {}).get("scorers", {})
    # Scenario scores require re-evaluating the approved plan. Keep them on the individual report.
    result = {name: dict(threshold=threshold, measured=0, passed=0)
              for name, threshold in rules.items() if name != "min_linked_percent"}
    for row in rows:
        metrics = dict(row["metrics"], total_tokens=row["totals"]["total"])
        if not row["missing"] and row["steps"]:
            metrics["retries"] = sum(bool((step.get("recovery") or {}).get("reason")) +
                                     (step.get("redeliveries") or 0) for step in row["steps"])
        for name, item in result.items():
            value = metrics.get(LIMITS[name])
            if value is not None:
                item["measured"] += 1
                item["passed"] += value <= item["threshold"]
    return result


def matched(current, previous, run, parent):
    return bool(previous and run.get("approval_digest") and
                run["approval_digest"] == parent.get("approval_digest") and
                current["entry"] == previous["entry"] and current["total"] and
                current["total"] == previous["total"] and not current["issue"] and not previous["issue"])


def report(run, current, previous, parent, rows, measure):
    policy = run["flow"].get("benchmark", {"scorers": {"max_rework": 0, "min_linked_percent": 100}})
    rules = policy["scorers"]
    tasks = {}
    by_id = {row["run"]["id"]: row for row in rows}
    evaluated = {m["id"]: m for m in (current, previous) if m}

    def evaluate(item):
        key = item["id"]
        if key not in evaluated:
            evaluated[key] = measure(item, by_id[key])
        return evaluated[key]

    for name, task in policy.get("tasks", {}).items():
        matches = [r["run"] for r in rows if r["run"].get("task") == task]
        trials = [r for r in matches if r.get("engineer_source")]
        case = tasks[name] = {"selected": run.get("task") == task, "attempts": len(matches), "trials": len(trials)}
        if not matches:
            continue
        latest = max(trials or matches, key=lambda r: (r.get("created", 0), r["id"]))
        case.update(run=latest["id"], scores=score(evaluate(latest), rules))
        baseline = by_id.get(latest.get("engineer_source"), {}).get("run")
        if (baseline and baseline["id"] != latest["id"] and baseline.get("task") == task
                and latest.get("base_sha") and latest["base_sha"] == baseline.get("base_sha")):
            case.update(source=baseline["id"], baseline=score(evaluate(baseline), rules),
                        comparable=matched(evaluate(latest), evaluate(baseline), latest, baseline))
    comparable = matched(current, previous, run, parent)
    result = {"tasks": tasks, "current": score(current, rules), "comparable": comparable}
    if previous:
        result["previous"] = score(previous, rules)
    if comparable:
        result["changes"] = {
            key: current[key] - previous[key]
            for key in ("total_tokens", "api_usd", "reported_usd", "duration", "rework", "interventions",
                        "linked_percent", "retries")
            if current[key] is not None and previous[key] is not None
        }
    return result
