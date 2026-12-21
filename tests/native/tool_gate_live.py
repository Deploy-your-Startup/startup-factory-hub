"""Real Windmill suspension and resumption with only the model boundary simulated."""

import json
import os
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from engine_check import SearchModel, call, connect, make_repo


class GateModel(SearchModel):
    def answer(self, messages):
        context = json.loads(messages[1]["content"]) if messages[0]["role"] == "system" else {}
        if context.get("station") == "publish":
            assert context["checks"] and "task" not in context and len(messages) == 2
            self.server.calls.append("publish")
            result = {"status": "pass", "title": "Explain empty results", "summary": "Show a clear notice."}
            self.respond({"role": "assistant", "content": json.dumps(result)}, False, False)
            return
        if context.get("station") == "review":
            if not context["discussion"]:
                result = {"status": "questions", "summary": "Check the scene.", "questions": ["Which view?"]}
                self.respond({"role": "assistant", "content": json.dumps(result)}, False, False)
                return
            assert context["discussion"][-1]["answer"] == "Empty search"
        if context.get("station") == "implement":
            if messages[-1]["role"] != "tool":
                self.server.calls.append("dispatch")
                def tool(name, command, index):
                    return {"id": str(index), "type": "function",
                            "function": {"name": name, "arguments": json.dumps({"command": command})}}
                edit = "sed -i 's/return \\(.*\\), \"\"/matches = \\1\\n    return matches, \"\" if matches else \"No matches\"/' search.py"
                calls = [tool("Bash", "exit 1", 1), tool("shell", edit, 2),
                         tool("shell", "echo invalid >> search.py", 3)]
                self.respond({"role": "assistant", "content": None, "tool_calls": calls}, False, False)
                return
            assert len([m for m in messages if m["role"] == "tool"]) == 3
        super().answer(messages)


def main():
    data = Path("/factory-data")
    os.environ.update(WM_BASE_URL="http://windmill:8000", WM_WORKSPACE="gate-test",
                      WM_TOKEN=(data / "native-ui-token").read_text().strip())
    with ThreadingHTTPServer(("127.0.0.1", 0), GateModel) as model:
        model.calls = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call("connect_provider", value=dict(name="Tool fixture", protocol="openai", model="fixture",
                                          base_url=f"http://127.0.0.1:{model.server_port}/v1", api_key="synthetic"))
        folder = Path(tempfile.mkdtemp(dir=data))
        repo = make_repo(folder, "search")
        policy = repo / "factory.yaml"
        from windmill_factory import factory_config, process_files

        document = factory_config.parse(policy.read_text())
        feature = document["workflows"]["feature"]
        feature["publish"].update(mode="pull_request", automatic=False)
        stations = feature["stations"]
        stations["implement"]["tool_policy"] = {"shell": "ask", "unknown": "pause"}
        stations["review"]["on"]["pass"] = "publish"
        stations["publish"] = dict(stations.pop("result"), kind="agent", role="result")
        policy.write_text(process_files.dump(document))
        subprocess.run(["git", "-C", str(repo), "commit", "-qam", "Ask about commands"], check=True)
        factory = connect(repo, "Tool review " + folder.name[-5:])
        rid = call("new_run", value=dict(factory_id=factory, task="Show a notice for an empty search"))["id"]
        print("Run", rid, flush=True)

        def wait(state, previous=None):
            for _ in range(160):
                run = call("run", run_id=rid)["run"]
                assert run["state"] != "stopped", run.get("error")
                if run["state"] == state and (not previous or run.get("gate_job_id") != previous):
                    return run
                time.sleep(0.35)
            raise AssertionError((state, run["state"], run["stage"]))

        plan = wait("awaiting_approval")
        call("decision", run_id=rid, value=dict(action="approve", digest=plan["approval_digest"]))
        prior = plan["gate_job_id"]
        for name, action in [("Bash", "tool_deny"), ("shell", "tool_once"), ("shell", "tool_deny")]:
            run = wait("needs_input", prior)
            prior = run["gate_job_id"]
            request = run["tool_request"]
            print("Tool", request["tool"], action, flush=True)
            assert request["tool"] == name and request["can_allow"] == (name == "shell")
            decision = dict(action=action, digest=request["digest"], question_id=request["id"])
            wrong = decision | {"digest": "stale"}
            assert call("decision", allow_error=True, run_id=rid, value=wrong)["error"]["status"] == 409
            if name == "Bash":
                wrong = decision | {"action": "tool_once"}
                assert call("decision", allow_error=True, run_id=rid, value=wrong)["error"]["status"] == 409
            if not os.getenv("MANUAL_GATE"):
                call("decision", run_id=rid, value=decision)
        question = wait("needs_input", prior)
        assert question["stage"] == "review"
        call("decision", run_id=rid, value=dict(action="reply", feedback="Empty search"))
        final = wait("completed")
        assert model.calls.count("dispatch") == model.calls.count("publish") == 1
        assert final["delivery"]["title"] == "Explain empty results"
        assert [e["decision"] for e in final["tool_events"]] == ["tool_deny", "tool_once", "tool_deny"]
        diagnosis = call("run_engineer", run_id=rid)
        report = diagnosis["current"]
        assert diagnosis["benchmark"]["current"]["completed"]["pass"]
        assert diagnosis["versions"][report["configuration"]]["completed"] >= 1
        assert report["stations"]["implement"]["calls"] >= 1
        assert report["owner_denials"] == 2 and report["policy_denials"] == 0
        assert report["interventions"] == 5
        print("Completed", rid, flush=True)


if __name__ == "__main__":
    main()
