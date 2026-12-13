"""Store local review comparisons separately from the Factory run and its decisions."""

from datetime import datetime, timezone
import json
import os
import tempfile
import uuid

from windmill_factory import core, requirement_evaluation


def reports_for_run(run_id):
    run = requirement_evaluation.require_run(run_id)
    reports = []
    for path in (core.DATA / "review-comparisons" / run_id).glob("*.json"):
        report = json.loads(path.read_text(encoding="utf-8"))
        if (
            report.get("schema") == 1
            and report.get("run_id") == run_id
            and report.get("approved_revision") == run.get("approved_sha")
        ):
            reports.append(report)
    return sorted(reports, key=lambda report: (report["created"], report["id"]), reverse=True)


def save(run_id, report):
    run = requirement_evaluation.require_run(run_id)
    if not run.get("approved_sha") or report["approved_revision"] != run["approved_sha"]:
        raise ValueError("Der Vergleich gehört zu einem anderen freigegebenen Planstand.")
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
