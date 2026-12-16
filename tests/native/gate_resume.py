"""Exercise a real nested question and separate approval with the scoped Hub token."""

import os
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
        factory = connect(make_repo(folder, "search"), folder.name)
        run_id = call("new_run", value={"factory_id": factory, "task": "structured question"})["id"]

        def wait(state):
            for _ in range(60):
                run = call("run", run_id=run_id)["run"]
                assert run["state"] != "stopped", run.get("error")
                if run["state"] == state:
                    return run
                time.sleep(0.5)
            raise AssertionError(f"Expected {state}, got {run['state']}")

        question = wait("needs_input")
        reply = {"action": "reply", "feedback": "Hello", "question_id": question["human_request"]["step_id"]}
        stale = call("decision", allow_error=True, run_id=run_id, value={**reply, "question_id": "old"})
        assert stale["error"]["status"] == 409
        call("decision", run_id=run_id, value=reply)
        approval = wait("awaiting_approval")
        assert approval["gate_job_id"] != question["gate_job_id"]
        assert [
            m["text"]
            for m in approval["messages"]
            if m.get("question_id") == reply["question_id"] and m["role"] == "user"
        ] == ["Hello"]
        duplicate = call("decision", allow_error=True, run_id=run_id, value=reply)
        assert duplicate["error"]["status"] == 409
        assert wait("awaiting_approval")["gate_job_id"] == approval["gate_job_id"]
        print("PASS scoped reply resumes planning and keeps approval separate")


if __name__ == "__main__":
    main()
