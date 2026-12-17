"""Run a rough request through the shared brief and review, without approving a build."""

import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import yaml

from line import project
from smoke import approved_edit, Model, ROOT, call, store, until


def main():
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Model) as server,
        tempfile.TemporaryDirectory(prefix="brief-", dir=ROOT / ".local/native-test") as directory,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        provider = call(
            "register_provider",
            value={
                "name": "Brief",
                "model": "fixture",
                "api_key": "brief-fixture",
                "base_url": f"http://127.0.0.1:{server.server_port}/v1",
            },
        )
        factory_id = project(Path(directory))["factory_id"]
        saved = call("read_factory_config", factory_id=factory_id)
        config = yaml.safe_load(saved["content"])
        for station in config["stations"].values():
            if station["kind"] == "agent":
                station.update(provider_id=provider["id"], model="fixture")
        approved_edit(
            "edit_factory_config",
            factory_id=factory_id,
            value={
                "revision": saved["revision"],
                "content": yaml.safe_dump(config, sort_keys=False),
            },
        )

        # GIVEN an incomplete idea WHEN the owner answers THEN the brief offers a draft.
        baseline = call("read_factory_config", factory_id=factory_id)
        session = call(
            "coach_message",
            value={"message": "Use Grill me once", "factory_id": factory_id, "connection_id": provider["id"]},
        )
        assert not session["proposal"]["error"], session["proposal"]["error"]
        run_id = call(
            "new_run",
            value={
                "factory_id": factory_id,
                "task": "rough greeting",
                "coach_session": session["id"],
                "proposal_id": session["proposal"]["id"],
            },
        )["id"]
        assert call("read_factory_config", factory_id=factory_id) == baseline
        run = until(run_id, {"needs_input", "stopped"})
        assert len(run["flow"]["stations"]) == 8
        assert len(run["previous"]["questions"]) == 1

        def reply(run, text="", action="reply"):
            call("decision", run_id=run_id, value={"action": action, "question_id": run["step"], "feedback": text})
            for _ in range(240):
                store.invalidate()
                current = store.get("runs", run_id)
                if current["state"] == "stopped":
                    raise AssertionError(current.get("error"))
                if (
                    current["state"] in {"needs_input", "awaiting_approval"}
                    and current["gate_job_id"] != run["gate_job_id"]
                ):
                    return current
                time.sleep(0.5)
            raise AssertionError("No new gate")

        offer = reply(run, "Hello")
        assert offer["previous"]["draft_offer"]
        # WHEN the owner edits the proposed scope THEN the next offer reflects it and still has no draft.
        edited = reply(offer, "Only on the home page.")
        assert edited["previous"]["questions"][0]["context"] == "Hello on the home page"
        assert edited["revision"] == 0
        # WHEN review identifies a missing choice THEN it goes back to the brief before approval.
        question = reply(edited, action="request_draft")
        assert question["state"] == "needs_input" and question["stage"] == "specify"
        assert not question.get("approved_sha")
        approval = reply(question, "Without exclamation mark")
        assert approval["state"] == "awaiting_approval" and not approval.get("approved_sha")
        call("decision", run_id=run_id, value={"action": "reject", "digest": approval["approval_digest"]})
        stopped = until(run_id, {"stopped"})
        assert stopped["stage"] == "approval" and "rejected" in stopped["error"]
        stages = [step["stage"] for step in call("run", run_id=run_id)["steps"]]
        assert "implement" not in stages and "stop" not in stages and "feedback" not in stages
        server.shutdown()
        print("PASS rough idea, edited scope, review clarification, rejected ticket without build")


if __name__ == "__main__":
    main()
