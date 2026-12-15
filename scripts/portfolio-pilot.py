"""Import a local portfolio and run its feature preflight through native Windmill."""

import argparse
import importlib
import json
import os
import sys
import time
from uuid import UUID
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
source = importlib.import_module("pilot.playbook")
native = importlib.import_module("windmill_factory.portfolio_flow")
store = importlib.import_module("windmill_factory.store")


save = importlib.import_module("windmill_factory.portfolio_runs").save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--playbook", type=Path, help="Explicit legacy pilot workflow (default: built-in pilot/portfolio.yaml)")
    parser.add_argument("--data", type=Path, default=ROOT / ".local/compose")
    sub = parser.add_subparsers(dest="action", required=True)
    importer = sub.add_parser("import")
    importer.add_argument("--reviewed", nargs=2, metavar=("JOB", "MERGE_SHA"))
    stage = sub.add_parser("stage", help="Prepare a pinned order for the hall")
    stage.add_argument("--title", required=True)
    run = sub.add_parser("run")
    for command in (stage, run):
        command.add_argument("--project", required=True)
        command.add_argument("--repo", type=Path, help="Local worktree of the registered project")
        command.add_argument("--ref", default="HEAD")
        command.add_argument("--brief", type=Path, required=True)
    args = parser.parse_args()
    default = (args.playbook or ROOT / "pilot/portfolio.yaml").read_bytes()
    catalog = source.portfolio(args.hub, default)
    if args.action == "import":
        if args.reviewed:
            job, merge = args.reviewed
            filename = str(UUID(job)) + ".json"
            run = json.loads((args.data / "discovery-runs" / filename).read_text())
            if run["job"] != job:
                parser.error("Discovery job mismatch")
            review = source.reviewed_cards(args.hub, catalog, run, merge)
            save(args.data / "discovery-reviews" / filename, review)
        save(args.data / "portfolio.json", catalog)
        print(f"Imported {len(catalog['halls'])} halls and {len(catalog['ideas'])} ideas.")
        return 0
    if args.project not in {hall["name"] for hall in catalog["halls"]}:
        parser.error("Unknown portfolio project")
    repo = args.repo or args.hub / "projects/startups" / args.project
    line, inputs = source.inputs(repo, args.ref, default, args.brief.read_text())
    if args.action == "stage":
        save(
            args.data / "portfolio-orders" / (args.project + ".json"),
            {"title": args.title, "line": line, "inputs": inputs},
        )
        print("Prepared order for", args.project, "at", inputs["revision"][:8])
        return 0
    os.environ.setdefault("WM_BASE_URL", "http://127.0.0.1:8787")
    if "WM_TOKEN" not in os.environ:
        os.environ["WM_TOKEN"] = (args.data / "native-admin-token").read_text().strip()
    job = store.request("POST", store.api("/jobs/run/preview_flow"), native.preview(line, inputs))
    print("Windmill job", job, flush=True)
    for _ in range(120):
        result = store.request("GET", store.api("/jobs_u/get/" + job))
        if "success" in result:
            if not result["success"]:
                raise RuntimeError(f"Windmill job {job} failed: {result.get('result')}")
            receipt = result["result"] | {"job": job, "project": args.project}
            save(args.data / "portfolio-runs" / (job + ".json"), receipt)
            save(args.data / "portfolio-latest" / (args.project + ".json"), receipt)
            print(json.dumps(receipt, ensure_ascii=False, indent=2))
            return 0 if receipt["outcome"] == "ready" else 2
        time.sleep(0.5)
    raise RuntimeError("Windmill job still pending: " + job)


if __name__ == "__main__":
    sys.exit(main())
