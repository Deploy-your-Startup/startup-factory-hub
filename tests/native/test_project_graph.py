"""A complete project line through Git, the editor, Windmill compilation and worker visits."""

import json
import uuid

import pytest
import yaml

from test_verification_evidence import Boundaries, CHECK, connect_project, local_workspace
from windmill_factory import actions, contracts, core, execution, factory_config, flow

SIMPLE = """version: 1
workflows:
  feature:
    start: implement
    publish: {mode: local, automatic: false, draft: true, target: main}
    limits: {rework: 1}
    benchmark:
      scorers: {max_rework: 0}
      tasks: {notice: Show the notice}
    stations:
      implement:
        kind: agent
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        checks: [checks.test]
        on: {pass: review, failed: implement}
      review:
        kind: agent
        on: {pass: complete, revise: implement, questions: implement, failed: stop}
"""


class Reviewer(Boundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        assert "spec_path" not in context and "openspec" not in messages[0]["content"].lower()
        if context["station"] == "review" and not self.server.reviewed:
            self.server.reviewed = True
            return {"role": "assistant", "content": json.dumps({"status": "revise", "summary": "Use the short text"})}
        return super().model(messages)


def test_three_station_order(tmp_path):
    # GIVEN no plan, approval, feedback relay or handoff
    with local_workspace(tmp_path, Reviewer) as (env, server, url):
        server.mode, server.reviewed = "pass", False
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Simple", {
            ".gitignore": "junit.xml\n", "check.py": CHECK,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": SIMPLE,
        }, ["case.txt"])
        view = actions.read_factory_config(project["factory_id"], "review")
        assert factory_config.parse(view["station_content"])["next"]["pass"] == "complete"
        run = core.start_run(project["id"], "Show the notice", project["factory_id"])
        rid = run["id"]
        run = core.get("runs", rid)
        assert set(run["flow"]["stations"]) == {"implement", "verify", "review"}
        assert "engine_human_" not in json.dumps(flow.definition(run))
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        # WHEN the first review asks for changes, return directly to implementation
        for stage in ["implement", "verify", "review"] * 2:
            assert core.get("runs", rid)["cursor"] == stage
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.execute_stage(rid, stage)
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.checkpoint(rid, "advance", stage)
        # THEN only the last checked candidate is available locally, without fabricated approval
        saved = core.get("runs", rid)
        assert saved["state"] == "completed" and not saved["approved_sha"]
        assert not saved.get("plan_snapshot") and saved["rework"] == 1
        report = actions.run_engineer(rid)
        assert report["benchmark"]["tasks"]["notice"]["selected"]
        assert report["benchmark"]["current"]["max_rework"] == {"threshold": 0, "pass": False, "value": 1}
        assert report["current"]["stations"]["review"]["visits"] == 2
        assert saved["delivery"]["sha"] == core.get("steps", saved["history"][-2])["result"]["verification_sha"]
        assert core.git(core.mirror(project), "show", saved["delivery"]["sha"] + ":case.txt") == "pass"


@pytest.mark.parametrize("change", ["bad-target", "bypass", "wrong-kind", "cycle", "unreachable", "remote"])
def test_invalid_graph(change):
    # GIVEN an invalid route or capability WHEN loading the project THEN reject it before Windmill
    doc = factory_config.parse(SIMPLE)
    feature = doc["workflows"]["feature"]
    nodes = feature["stations"]
    if change == "bad-target":
        nodes["review"]["on"]["questions"] = "missing"
    if change == "bypass":
        nodes["verify"]["on"]["failed"] = "complete"
    if change == "wrong-kind":
        nodes["verify"]["kind"] = "agent"
    if change == "cycle":
        nodes["review"]["on"]["pass"] = "implement"
    if change == "unreachable":
        nodes["verify"]["on"]["pass"] = "complete"
    if change == "remote":
        feature["publish"]["mode"] = "pull_request"
    with pytest.raises(ValueError):
        contracts.overlay(yaml.safe_dump(doc), {})



def test_minimal_line_compiles_without_optional_stations():
    # GIVEN just one operation WHEN compiling THEN Windmill sees only the declared station.
    from windmill_factory import feature_layout
    doc = {"version": 1, "workflows": {"feature": {"start": "edit", "stations": {
        "edit": {"role": "implement", "kind": "agent", "on": {"pass": "complete", "failed": "stop"}}
    }}}}
    graph = feature_layout.resolve_feature(contracts.overlay(yaml.safe_dump(doc), {}), {})
    assert list(graph["stations"]) == ["edit"]
    assert graph["publish"]["mode"] == "none"
    assert graph["stations"]["edit"]["next"] == {"pass": "complete", "failed": "stop"}
    assert "prepare_gate" not in json.dumps(flow.definition({"flow": graph}))


def test_benchmark_survives_round_trip_without_executing_project_code():
    from windmill_factory import blueprint

    # GIVEN a complete feature graph WHEN editing THEN preserve its evaluation rules
    graph = contracts.overlay(SIMPLE, {})
    doc = blueprint.write(graph, {})
    assert doc["workflows"]["feature"]["benchmark"] == graph["benchmark"]
    # WHEN a scorer requests execution or a nonnumeric limit THEN reject the project contract
    for invalid in [{"command": "run"}, {"max_tokens": True}, {"min_linked_percent": 101}]:
        doc["workflows"]["feature"]["benchmark"]["scorers"] = invalid
        with pytest.raises(ValueError, match="benchmark"):
            contracts.overlay(yaml.safe_dump(doc), {})
