from windmill_factory import channels


def test_line_controls_available_outcomes(monkeypatch):
    monkeypatch.setattr(channels.core, "human_request", lambda run: {"kind": "decision"})
    station = {"label": "Dispatch", "outcomes": ["approve", "reject"]}
    run = dict(id="order", stage="choice", state="awaiting_approval", gate_job_id="first",
               flow={"stations": {"choice": station}})
    first, actions = channels.present(run)
    assert [a["label"] for a in first["actions"]] == ["Approve", "Reject"]
    assert channels.present(run, "first")[0]["actions"] == []
    station["outcomes"] = ["reject"]
    run["gate_job_id"] = "next"
    second, updated = channels.present(run)
    assert [a["label"] for a in second["actions"]] == ["Reject"]
    assert not actions.keys() & updated.keys()
