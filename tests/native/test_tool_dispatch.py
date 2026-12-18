"""Test actual action dispatch across a checkpoint, with an in-process model fixture."""

import json

import pytest

from windmill_factory import tool_gate, worker


def dispatch(tmp_path, args, name, station):
    history = []
    config = dict(workdir=tmp_path, command_timeout=4, max_turns=3, prompt="test", context={},
                  tool_station=station, access={"tools": station.get("tools")},
                  harness={"actions": {"scripts.example": {"argv": ["sh", "-c", "echo ok >> proof"]}}},
                  tool_binding=dict(stage="implement", sha="abc", run_id="foo", job_id="one"),
                  tool_record=history.append, tool_sensitive=lambda value: "private-value" in value)

    def model(payload):
        if payload["messages"][-1]["role"] == "tool":
            response = json.loads(payload["messages"][-1]["content"])
            assert response["feedback"] == "continue"
            message = {"role": "assistant", "content": '{"status":"pass"}'}
        else:
            message = {"role": "assistant", "tool_calls": [
                {"id": "a", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return {"choices": [{"message": message}]}

    with pytest.raises(tool_gate.Pause) as pause:
        worker.main(config, model)
    assert not (tmp_path / "proof").exists()
    assert "private-value" not in json.dumps(pause.value.request)
    return config, model, pause.value.request, history


def test_named_action_only_runs_after_consent(tmp_path):
    station = {"tools": ["scripts.example"], "tool_policy": {"scripts.example": "ask"}}
    config, model, request, history = dispatch(tmp_path, {"id": "scripts.example"}, "run_action", station)
    assert request["can_allow"] and "proof" in request["preview"]
    config["tool_answer"] = dict(request, action="tool_once", feedback="continue")
    assert worker.main(config, model)["status"] == "pass"
    assert (tmp_path / "proof").read_text() == "ok\n"
    assert history[0]["decision"] == "tool_once"


@pytest.mark.parametrize("name,cmd", [("Bash", "touch proof"), ("shell", "echo private-value > proof"),
                                      ("shell", "echo token=example > proof")])
def test_unknown_or_hidden_call_cannot_be_authorized(tmp_path, name, cmd):
    station = {"tool_policy": {"shell": "ask", "unknown": "pause"}}
    config, model, request, history = dispatch(tmp_path, {"command": cmd}, name, station)
    assert not request["can_allow"] and not request["can_remember"]
    config["tool_answer"] = dict(request, action="tool_deny", feedback="continue")
    assert worker.main(config, model)["status"] == "pass"
    assert "private-value" not in json.dumps(history)
    assert not (tmp_path / "proof").exists()
