"""Store local review comparisons separately from the Factory run and its decisions."""

from datetime import datetime, timezone
import json
import os
import tempfile
import uuid

from windmill_factory import core, requirement_evaluation


def matching_trials(report, candidate):
    """The false-alarm control deliberately starts from the repaired candidate."""
    if not requirement_evaluation.sha(candidate):
        return False
    tasks = report.get("tasks")
    if not isinstance(tasks, list):
        return False
    matched = False
    for task in tasks:
        if not isinstance(task, dict):
            return False
        start = task.get("start_revision")
        if not requirement_evaluation.sha(start):
            return False
        if task.get("id") != "false-alarm":
            if start != candidate:
                return False
            matched = True
        pairs = task.get("pairs")
        if not isinstance(pairs, list) or not pairs:
            return False
        for pair in pairs:
            arms = pair.get("arms") if isinstance(pair, dict) else None
            if not isinstance(arms, dict) or any(
                not isinstance(arms.get(key), dict) or arms[key].get("start_revision") != start
                for key in ("A", "B")
            ):
                return False
    return matched


def same_revisions(run, report, *, reading=False):
    expected = {
        "base_revision": run.get("base_sha"),
        "approved_revision": run.get("approved_sha"),
        "candidate_revision": (run.get("delivery") or {}).get("sha"),
    }
    if report.get("source") == "synthetic-loopback" and not matching_trials(report, expected["candidate_revision"]):
        return False
    # The first synthetic comparison format never stored a candidate.
    # Preserve it in history only. New writes always require all three revisions.
    if (
        reading and "candidate_revision" not in report
        and report.get("source") == "synthetic-loopback"
        and report.get("rule") == {"id": "requirement-evidence", "version": 1}
    ):
        del expected["candidate_revision"]
    return all(requirement_evaluation.sha(value) and report.get(key) == value for key, value in expected.items())


def reports_for_run(run_id):
    run = requirement_evaluation.require_run(run_id)
    reports = []
    for path in (core.DATA / "review-comparisons" / run_id).glob("*.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        if (
            report.get("schema") == 1
            and report.get("run_id") == run_id
            and same_revisions(run, report, reading=True)
        ):
            reports.append(report)
    return sorted(reports, key=lambda report: (report["created"], report["id"]), reverse=True)


def save(run_id, report):
    run = requirement_evaluation.require_run(run_id)
    if report.get("run_id", run_id) != run_id or not same_revisions(run, report):
        raise ValueError("The comparison does not match the base, approval and candidate of this run.")
    report = report | {
        "schema": 1,
        "run_id": run_id,
        "id": uuid.uuid4().hex,
        "created": datetime.now(timezone.utc).isoformat(),
    }
    folder = core.DATA / "review-comparisons" / run_id
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / (report["id"] + ".json")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder) as pending:
        json.dump(report, pending, ensure_ascii=False, indent=2)
        pending.write("\n")
        pending.flush()
        os.link(pending.name, target)
    return target
