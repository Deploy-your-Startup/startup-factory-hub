"""Factory Engineer knows the installed Hub, names a cause and remembers earlier attempts."""

import json

import pytest
from test_coach_contracts import Services, VISIT, finished_run, workspace  # noqa: F401

from windmill_factory import (
    coach, coach_context, core, engineer, engineer_cause, engineer_memory, factory_config, hub_knowledge, line_review,
    store,
)

RUN = "aaaaaaaaaaaa"
CHANGE = {"stations": {"implement": {"instructions": "Check denied access before handoff."}}}


@pytest.fixture
def order(workspace, monkeypatch):  # noqa: F811
    def remove(self):
        self.server.records.pop("f/factory/" + self.path.split("/f/factory/")[-1], None)
        self.reply(True)

    monkeypatch.setattr(Services, "do_DELETE", remove, raising=False)
    request = finished_run(workspace, state="stopped", stage="result", previous={"status": "failed"}, rework=2)
    request.pop("conversation_review")
    workspace.records[store.record_path("steps", VISIT)] = dict(
        id=VISIT, run_id=RUN, stage="result", state="failed", created=2, finished=3,
        result={"status": "failed", "summary": "KeyError: 'resources'"})
    return request


def diagnosed(cause, *evidence, **extra):
    return {"reply": "Checked.", "diagnosis": {
        "cause": cause, "explanation": "The author station failed before a model call.", "evidence": list(evidence)}, **extra}


def test_every_station_setting_is_explained_and_matches_the_proposal_rules():
    # GIVEN the settings this Hub validates THEN a new one cannot ship without telling the Engineer
    assert set(hub_knowledge.SETTINGS) == factory_config.OPTIONS
    settings = hub_knowledge.describe(engineer.EDITABLE)["station_settings"]
    assert {key for key, row in settings.items() if row["engineer_may_propose"]} == {"instructions", "checks"}
    for key in factory_config.OPTIONS - engineer.EDITABLE:
        with pytest.raises(ValueError, match="permissions"):
            engineer.validate({"patch": {"stations": {"implement": {key: None}}}}, core.FLOW, [])


def test_hub_guides_and_code_are_readable_but_nothing_else(workspace, order, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HUB_REVISION", "abc1234")
    reader = coach_context.Reader("hall")
    guides = reader.inspect("hub_list", query="0009-factory-engineer")
    assert guides["hub_revision"] == "abc1234" and guides["total"] == 1
    assert reader.inspect("hub_read", path="docs/adr/0009-factory-engineer.md")["items"][0].startswith("# ADR 0009")
    hits = reader.inspect("hub_search", query="def bind_trial")["items"]
    assert [hit["path"] for hit in hits] == ["windmill_factory/engineer.py"]
    for path in ("compose.yaml", "../secret.py", "windmill_factory/../compose.yaml", str(core.ROOT / "README.md"), ""):
        with pytest.raises(ValueError, match="not a guide"):
            reader.inspect("hub_read", path=path)
    # AND the Engineer starts with that knowledge, other conversations do not pay for it
    coach.discuss("Diagnose", **order)
    assert workspace.context["hub"]["revision"] == "abc1234"
    assert "docs/adr/0014-native-agent-sessions.md" in workspace.context["hub"]["guides"]
    assert "hub_report" in workspace.requests[-1][0]["content"]
    coach.discuss("What does this do?", factory_id="hall")
    assert "hub" not in workspace.context and "hub_report" not in workspace.requests[-1][0]["content"]


def test_hub_defect_becomes_a_report_and_never_an_instruction(workspace, order):  # noqa: F811
    # GIVEN an internal exception WHEN the agent traces it to the Hub
    evidence = [{"run_id": RUN, "step_id": VISIT}, {"hub_path": "windmill_factory/engineer.py"},
                {"hub_path": "windmill_factory/invented.py"}, {"run_id": "bbbbbbbbbbbb"}, "broken"]
    report = {"title": "Author station fails\nwithout resources", "observed": "KeyError before the first call.",
              "expected": "The author receives the plan.", "steps": "Use a planning value as input."}
    workspace.proposal = diagnosed("hub", *evidence, hub_report=report)
    session = coach.discuss("Diagnose", **order)
    diagnosis = session["messages"][-1]["diagnosis"]
    # THEN only references the Hub can find remain and the report names them
    assert diagnosis["cause"] == "hub" and session["proposal"] is None
    assert diagnosis["evidence"] == [{"run_id": RUN, "step_id": VISIT, "station": "result"},
                                     {"hub_path": "windmill_factory/engineer.py"}]
    assert diagnosis["report"].startswith("# Author station fails without resources\n")
    assert VISIT in diagnosis["report"] and "invented" not in diagnosis["report"]
    # AND a change beside a Hub defect or an outage is refused
    for cause in ("hub", "outage"):
        workspace.proposal = diagnosed(cause, evidence[0], patch=CHANGE)
        refused = coach.discuss("Diagnose", **order)
        assert "does not fix this cause" in refused["proposal"]["error"]
        with pytest.raises(ValueError):
            coach.apply(refused["id"], refused["proposal"]["id"])


def test_cause_without_run_evidence_is_not_established(workspace, order):  # noqa: F811
    workspace.records[store.record_path("runs", "cccccccccccc")] = dict(
        core.get("runs", RUN), id="cccccccccccc", factory_id="elsewhere")
    for reference in ({"hub_path": "windmill_factory/engineer.py"}, {"run_id": "cccccccccccc"}, {"run_id": "../x"},
                      {"run_id": RUN, "step_id": "22222222-2222-4222-8222-222222222222"}):
        workspace.proposal = diagnosed("hub", reference)
        diagnosis = coach.discuss("Diagnose", **order)["messages"][-1]["diagnosis"]
        assert (diagnosis["cause"], diagnosis["unconfirmed"]) == ("unknown", "hub") and "report" not in diagnosis
    assert engineer_cause.check({"diagnosis": {"cause": "guess"}}, "hall") is None


def test_line_remembers_proposals_trials_and_adoption(workspace, order):  # noqa: F811
    # GIVEN a proposal for a gap in the line that the owner tried
    workspace.proposal = diagnosed("line", {"run_id": RUN}, patch=CHANGE)
    first = coach.discuss("Diagnose", **order)
    assert not first["proposal"]["error"]
    trial = dict(core.get("runs", RUN), id="dddddddddddd", created=20, stage="review", rework=3,
                 engineer_source=RUN, engineer_proposal=first["proposal"]["id"])
    core.put("runs", trial["id"], trial)
    # WHEN another conversation about this line starts
    workspace.proposal = diagnosed("line", {"run_id": RUN}, patch={"stations": {"review": {"instructions": "Name the case."}}})
    second = coach.discuss("Try again", **order)
    # THEN the agent knows the earlier change and that its trial failed
    known = workspace.context["engineer"]["memory"]
    assert len(known) == 1 and known[0]["status"] == "proposed" and known[0]["cause"] == "line"
    assert any("Instructions" in title for title in known[0]["changes"])
    assert known[0]["trials"] == [{"run_id": trial["id"], "state": "stopped", "rework": 3, "stopped_at": "review"}]
    assert known[0]["source"]["rework"] == 2
    # AND a question changes nothing, a refined proposal replaces only the open one
    workspace.proposal = {"reply": "It names the case."}
    asked = coach.discuss("Why?", session_id=second["id"], run_id=RUN, factory_id="hall")
    assert asked["proposal"] is None and len(engineer_memory.recall(core.get("runs", RUN))) == 2
    workspace.proposal = {"reply": "Shorter.", "patch": {"stations": {"review": {"instructions": "Name it."}}}}
    refined = coach.discuss("Shorter", session_id=second["id"], run_id=RUN, factory_id="hall")
    coach.apply(refined["id"], refined["proposal"]["id"])
    newest, oldest = engineer_memory.recall(core.get("runs", RUN))
    assert (newest["status"], newest["finding"], newest["cause"]) == ("adopted", "Shorter.", "line")
    assert newest["commit"] == coach.read(refined["id"])["process_commit"] and oldest["trials"]
    # AND other lines stay separate, and deleting a chat removes what was remembered from it
    assert engineer_memory.recall(dict(core.get("runs", RUN), factory_id="elsewhere")) == []
    coach.delete(refined["id"])
    assert [e["session"] for e in engineer_memory.recall(core.get("runs", RUN))] == [first["id"]]
    coach.delete(first["id"])
    assert store.record_path("engineer_memory", line_review.key(core.get("runs", RUN))) not in workspace.records


def test_memory_is_bounded_and_holds_no_order_text(workspace, order):  # noqa: F811
    run = core.get("runs", RUN)
    for number in range(engineer_memory.LIMIT + 3):
        engineer_memory.remember(run, {"id": f"s{number}"}, "Finding", None)
    entries = engineer_memory.load(line_review.key(run))
    assert len(entries) == engineer_memory.LIMIT and entries[-1]["session"] == f"s{engineer_memory.LIMIT + 2}"
    assert run["task"] not in json.dumps(entries)
