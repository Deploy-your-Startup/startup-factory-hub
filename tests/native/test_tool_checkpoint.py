"""One logical step and one checkout across native tool decisions."""

import json
import uuid

import pytest

from test_verification_evidence import Boundaries, approve_order, local_workspace, project_at
from windmill_factory import core, execution, flow
from windmill_factory.errors import ActionError


class ToolBoundary(Boundaries):
    def model(self, messages):
        if json.loads(messages[1]["content"])["station"] == "implement":
            self.server.turns += 1
        return super().model(messages)


def job(env):
    key = str(uuid.uuid4())
    env.setenv("WM_JOB_ID", key)
    return key


@pytest.mark.parametrize("action", ["tool_once", "tool_deny"])
def test_checkpoint_binds_request_and_does_not_repeat_model(tmp_path, action):
    with local_workspace(tmp_path, ToolBoundary) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        repo = tmp_path / "source"
        project = project_at(repo, rework=True)
        path = repo / "factory.yaml"
        path.write_text(path.read_text().replace("      implement:", "      implement:\n        tool_policy: {shell: ask}"))
        core.git(repo, "commit", "-qam", "Ask before running shell commands")
        server.mode = "pass-tool"
        server.turns = 0

        # GIVEN a pinned project with an interactive shell policy
        run = core.start_run(project["id"], "Add a notice", project["factory_id"])
        rid = run["id"]
        approve_order(run, env)
        assert "tool_pause" in json.dumps(flow.for_run(core.get("runs", rid)))

        # WHEN the worker reaches the tool and a duplicate job is delivered
        step = job(env)
        target = core.DATA / "jobs" / step / "repo" / "case.txt"
        for _ in range(2):
            assert execution.execute_stage(rid, "implement")["status"] == "tool_pause"
        assert not target.exists() and server.turns == 1
        gate_id = job(env)
        execution.prepare_gate(rid, "tool", "implement")
        paused = core.get("runs", rid)
        request = paused["tool_request"]
        assert paused["state"] == "needs_input" and request["tool"] == "shell"
        choice = dict(action=action, question_id=request["id"], digest=request["digest"])

        # THEN neither a free-text reply nor a stale prompt can authorize the action
        job(env)
        for override in [{"action": "reply"}, {"question_id": "other"}, {"digest": "other"}]:
            with pytest.raises(ActionError):
                execution.consume_gate(rid, choice | override, gate_id)
        execution.consume_gate(rid, choice, gate_id)
        job(env)
        with pytest.raises(ActionError):
            execution.consume_gate(rid, choice, gate_id)
        assert not target.exists()
        assert execution.execute_stage(rid, "implement")["status"] == "pass"
        assert server.turns == 2
        if action == "tool_once":
            assert target.read_text() == "pass-tool"
        else:
            assert not target.exists()
        final = core.get("runs", rid)
        assert final["history"].count(step) == 1
        assert not final.get("tool_request") and not final.get("tool_grants")


class BatchBoundary(ToolBoundary):
    def model(self, messages):
        message = super().model(messages)
        if "tool_calls" in message:
            message["tool_calls"] = [
                {"id": str(i), "type": "function", "function": {
                    "name": "shell", "arguments": json.dumps({"command": f"printf {letter} >> case.txt"}),
                }}
                for i, letter in enumerate("aab")
            ]
        elif json.loads(messages[1]["content"])["station"] == "implement":
            assert [m["tool_call_id"] for m in messages if m["role"] == "tool"] == ["0", "1", "2"]
        return message


def test_remember_applies_to_identical_call_only(tmp_path):
    with local_workspace(tmp_path, BatchBoundary) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        repo = tmp_path / "source"
        project = project_at(repo, rework=True)
        path = repo / "factory.yaml"
        path.write_text(path.read_text().replace("      implement:", "      implement:\n        tool_policy: {shell: ask}"))
        core.git(repo, "commit", "-qam", "Ask about each command")
        server.mode = "pass-tool"
        server.turns = 0

        # GIVEN two identical commands then one different command in a single model response
        run = core.start_run(project["id"], "Add a notice", project["factory_id"])
        rid = run["id"]
        approve_order(run, env)
        step = job(env)
        target = core.DATA / "jobs" / step / "repo" / "case.txt"

        # WHEN the first command is remembered, the second is covered and the third needs a new gate
        for action in ("tool_run", "tool_deny"):
            assert execution.execute_stage(rid, "implement")["status"] == "tool_pause"
            assert server.turns == 1
            if action == "tool_run":
                assert not target.exists()
            else:
                assert target.read_text() == "aa"
            gate_id = job(env)
            execution.prepare_gate(rid, "tool", "implement")
            request = core.get("runs", rid)["tool_request"]
            job(env)
            choice = dict(action=action, question_id=request["id"], digest=request["digest"])
            execution.consume_gate(rid, choice, gate_id)
            job(env)
        # THEN the first two are not repeated when the last one is denied
        assert execution.execute_stage(rid, "implement")["status"] == "pass"
        assert server.turns == 2 and target.read_text() == "aa"
        final = core.get("runs", rid)
        assert final["tool_counts"] == {"tool_run": 1, "remembered": 1, "tool_deny": 1}
        assert [event["decision"] for event in final["tool_events"]] == ["tool_run", "remembered", "tool_deny"]
