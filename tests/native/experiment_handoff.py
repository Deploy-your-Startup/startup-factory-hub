"""A supported measurement and two owner actions lead to one separately approved Git order."""

import json
import time

from linked import finish
from smoke import call, connected_factory, store, until


def decide(run_id, stage, feedback=""):
    for _ in range(240):
        store.invalidate()
        run = store.get("runs", run_id)
        assert run["state"] != "stopped", run.get("error")
        if run["state"] == "awaiting_approval" and run["stage"] == stage:
            call("decision", run_id=run_id, value={
                "action": "approve", "digest": run["gate_digest"], "feedback": feedback,
            })
            return
        time.sleep(0.5)
    raise AssertionError(f"Missing experiment decision at {stage}")


def main():
    # GIVEN a connected Git project and opt-in rule with a measured outcome
    server, factory, _, _, _ = connected_factory(
        "Experiment handoff", station_options="  experiment:\n    on: {approved: {workflow: feature}}\n",
    )
    try:
        plan = {
            "hypothesis": "Welcome visitors", "audience": "Visitors", "distribution": "Landing page",
            "event": "Start", "source": "Counters", "start": "2026-01-01", "end": "2026-01-03",
            "minimum": 10, "target": 3,
        }
        run_id = call("start_experiment", factory_id=factory["id"], value=plan)["id"]
        decide(run_id, "record", json.dumps({
            "eventCount": 4, "sampleSize": 10, "source": "Counters", "recordedAt": "2026-01-04",
        }))
        decide(run_id, "choose")
        run = until(run_id, {"completed", "stopped"})
        assert run["state"] == "completed" and not run.get("feature_run_id")

        # WHEN the owner separately requests the follow-up and retries the same action
        digest = call("run", run_id=run_id)["experiment"]["feature_digest"]
        assert digest
        order = {"experiment_id": run_id, "experiment_digest": digest}
        feature = call("new_run", value=order)
        assert feature["experiment_source"]["run_id"] == run_id and not feature["approved_sha"]
        assert call("new_run", value=order)["id"] == feature["id"]

        # THEN the normal feature flow still needs its own approval, checks and review.
        child = finish(feature["id"])
        assert child["delivery"]["sha"] != child["sha"]
        assert call("run", run_id=run_id)["run"]["feature_run_id"] == feature["id"]
        print("PASS experiment to feature, separate owner action, replay and fresh Git approval", flush=True)
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
