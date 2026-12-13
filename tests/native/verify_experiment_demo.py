"""Verify the persisted Windmill flows and Hub visits produced by experiment-browser.cjs."""

import argparse
import json
import os
import time
from pathlib import Path

from prepare_experiment_demo import call, store


def finished_job(job_id):
    for _ in range(120):
        job = store.request("GET", store.api("/jobs_u/get/" + job_id))
        if "success" in job:
            assert job["success"], job.get("result")
            return job
        time.sleep(0.25)
    raise AssertionError(f"Native job has not finished: {job_id}")


def belongs_to(job, root_id):
    while job.get("parent_job"):
        if job["parent_job"] == root_id:
            return True
        job = finished_job(job["parent_job"])
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(".local/demo"))
    args = parser.parse_args()
    settings = json.loads((args.data / "windmill-native.json").read_text())
    os.environ.setdefault("WM_BASE_URL", settings["base_url"])
    os.environ["WM_WORKSPACE"] = settings["workspace"]
    os.environ["WM_TOKEN"] = (args.data / "native-admin-token").read_text().strip()
    ids = json.loads((args.output / "experiment-runs.json").read_text())
    scenario = json.loads((args.output / "experiment.json").read_text())["scenario"]
    evidence = {}
    for case, run_id in ids.items():
        detail = call("run", run_id=run_id)
        run, steps, experiment = detail["run"], detail["steps"], detail["experiment"]
        graph = run["configuration"]["flow"]
        assert graph["engine"] == 1 and graph["storage"] == "records" and graph["publish"] == {"mode": "none"}
        assert run["execution"] == "windmill" and run["project_id"] is None and run["branch"] is None
        assert not run.get("published") and not run.get("pr_url") and not run.get("delivery")
        root = finished_job(run["windmill_job_id"])
        assert root["script_path"] == run["windmill_flow_path"]
        definition = store.request("GET", store.api("/flows/get/" + root["script_path"]))
        outcomes = [(item["source"], item["outcome"], item["target"]) for item in run["transitions"]]
        if case == "aborted":
            assert run["state"] == "stopped" and experiment["decision"] == "reject"
            assert experiment["spec"]["primaryKpi"]["minimumSample"] == 8
            assert experiment["spec"]["primaryKpi"]["successAtLeast"] == 2
            assert outcomes == [("record", "reject", "stop")]
            assert not experiment["measurements"]
        else:
            assert run["state"] == "completed" and experiment["decision"] == "approve"
            assert outcomes == [
                ("record", "approve", "measure"), ("measure", "pass", "choose"),
                ("choose", "revise", "measure"), ("measure", "pass", "choose"),
                ("choose", "approve", "complete"),
            ]
            evaluations = [item["evaluation"]["verdict"] for item in experiment["measurements"]]
            assert evaluations == ["inconclusive", "supported"]
            records = [item["observation"] for item in experiment["measurements"]]
            assert [{k: item[k] for k in ("sampleSize", "eventCount")} for item in records] == scenario["observations"]
            for item in experiment["measurements"]:
                job = finished_job(item["visit_id"])
                assert job["script_path"] == "f/factory/execute_stage" and belongs_to(job, root["id"])
        evidence[case] = {"run_id": run_id, "windmill_job": root["id"], "flow": definition["value"],
                          "transitions": run["transitions"], "visits": steps, "experiment": experiment}
    (args.output / "experiment-windmill.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print("PASS native Windmill receipts for abort, measurement visits, bounded return, and owner completion")


if __name__ == "__main__":
    main()
