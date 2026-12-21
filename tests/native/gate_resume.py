"""Exercise a real nested question and separate approval with the scoped Hub token."""

import os
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from engine_check import Model, call, connect, make_repo


def main():
    data = Path("/factory-data")
    os.environ.update(
        WM_BASE_URL="http://windmill:8000",
        WM_WORKSPACE="gate-test",
        WM_TOKEN=(data / "native-ui-token").read_text().strip(),
    )
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as model:
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call(
            "connect_provider",
            value={
                "name": "Gate fixture",
                "protocol": "openai",
                "model": "fixture",
                "base_url": f"http://127.0.0.1:{model.server_port}/v1",
                "api_key": "synthetic",
            },
        )
        folder = Path(tempfile.mkdtemp(dir=data))
        factory = connect(make_repo(folder, "search", "brief"), folder.name)
        client = dict(factory=factory, actor="tester", channel="demo", thread="first")

        def send(**fields):
            return call("conversation", value={**client, **fields})

        opening = dict(start=True, event="open", text="structured question")
        run_id = send(**opening)["run"]
        assert send(**opening)["run"] == run_id

        def wait(state, previous=None):
            for _ in range(60):
                run = call("run", run_id=run_id)["run"]
                assert run["state"] != "stopped", run.get("error")
                if run["state"] == state and run.get("gate_job_id") != previous:
                    return run
                time.sleep(0.5)
            raise AssertionError(f"Expected {state}, got {run['state']}")

        question = wait("needs_input")
        # A scoped read must include this order's steps and keep messages out of the board.
        detail = call("run", run_id=run_id)
        assert detail["steps"] and all(step["run_id"] == run_id for step in detail["steps"])
        assert [v["step"] for v in detail["diagnostics"]] == [s["id"] for s in detail["steps"]]
        assert any(v["seconds"] is not None for v in detail["diagnostics"])
        board = call("state", compact=True, initial=True)
        summary = next(item for item in board["runs"] if item["id"] == run_id)
        assert "messages" not in summary and summary["human_request"] == question["human_request"]
        repeat = call("state", compact=True, initial=True, revision=board["revision"])
        assert repeat == {"unchanged": True, "revision": board["revision"]}
        reply = {"action": "reply", "feedback": "Hello", "question_id": question["human_request"]["step_id"]}
        stale = call("decision", allow_error=True, run_id=run_id, value={**reply, "question_id": "old"})
        assert stale["error"]["status"] == 409
        # GIVEN a clarification, WHEN a draft is requested early, THEN it stays open.
        def accept(current):
            return {"action": "request_draft", "question_id": current["human_request"]["step_id"]}

        def rejected(value):
            assert call("decision", allow_error=True, run_id=run_id, value=value)["error"]["status"] == 409

        rejected(accept(question))
        [answer] = send()["actions"]
        assert answer["input"] == "text"
        submission = dict(action=answer["id"], text="Hello", event="reply")
        send(**submission)
        send(**submission)
        offer = wait("needs_input", question["gate_job_id"])
        assert offer["human_request"]["draft_offer"]
        rejected({"action": "request_draft"})
        rejected(accept(question))
        stale = call("conversation", allow_error=True, value={**client, **submission, "event": "late"})
        assert stale["error"]["status"] == 409
        # WHEN the label is typed as feedback THEN it cannot authorize a draft.
        call("decision", run_id=run_id, value={**accept(offer), "action": "reply", "feedback": "Draft ticket"})
        current = wait("needs_input", offer["gate_job_id"])
        assert current["human_request"]["draft_offer"]
        rejected(accept(offer))
        [draft] = [a for a in send()["actions"] if a["input"] == "button"]
        send(action=draft["id"], event="draft")
        approval = wait("awaiting_approval")
        rejected(accept(current))
        view = send()
        assert "proposal.md" in view["text"]
        assert "Approve" in [a["label"] for a in view["actions"]]
        assert approval["draft_requested"] and not approval.get("approved_sha")
        assert approval["gate_job_id"] != question["gate_job_id"]
        assert [
            m["text"]
            for m in approval["messages"]
            if m.get("question_id") == reply["question_id"] and m["role"] == "user"
        ] == ["Hello"]
        duplicate = call("decision", allow_error=True, run_id=run_id, value=reply)
        assert duplicate["error"]["status"] == 409
        assert wait("awaiting_approval")["gate_job_id"] == approval["gate_job_id"]
        # GIVEN a blocker followed by advice only, WHEN the plan returns from revision,
        # THEN the real flow waits for approval and preserves advice across both reviews.
        run_id = call("new_run", value={"factory_id": factory, "task": "Review a greeting"})["id"]
        offer = wait("needs_input")
        call("decision", run_id=run_id, value=accept(offer))
        reviewed = wait("awaiting_approval")
        assert reviewed["revision"] == 2 and not reviewed.get("approved_sha")
        assert reviewed["plan_advice"] == ["Check long names.", "Try another viewport."]
        print("PASS scoped reply resumes planning and keeps approval separate")
        other = connect(make_repo(folder, "direct"), folder.name + "-direct")
        subprocess.run(["node", "tests/native/channel-http.mjs", other], check=True, timeout=150, env={
            **os.environ, "PORT": "18787", "HOST": "127.0.0.1",
            "FACTORY_LOCAL_UI_KEY_FILE": str(data / "native-ui-token"),
        })


if __name__ == "__main__":
    main()
