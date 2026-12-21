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


def repeated_reviews():
    feature = factory_config.parse(SIMPLE)["workflows"]["feature"]
    nodes = feature["stations"]
    review = nodes.pop("review")
    nodes["verify"]["on"]["pass"] = "design"
    for name, target in [("design", "copy"), ("copy", "accessibility"), ("accessibility", "complete")]:
        nodes[name] = {**review, "role": "review", "instructions": "Inspect " + name,
                       "on": {**review["on"], "pass": target}}
    return {"version": 1, "workflows": {"feature": feature}}


@pytest.mark.parametrize("returns", [0, 1])
def test_repeatable_review_round_trip_and_evidence(tmp_path, returns):
    from windmill_factory import blueprint

    class Specialist(Boundaries):
        def model(self, messages):
            context = json.loads(messages[1]["content"])
            stage = context["station"]
            if stage in ("design", "copy", "accessibility"):
                assert "Inspect " + stage in messages[0]["content"]
                assert ("COPY_POLICY" in messages[0]["content"]) == (stage == "copy")
                assert context["previous"]["checks"][0]["revision"] == context["candidate_sha"]
                if stage == "accessibility" and not self.server.reviewed:
                    self.server.reviewed = True
                    return {"role": "assistant", "content": json.dumps({"status": "revise", "summary": "Fix contrast"})}
            return super().model(messages)

    # GIVEN three independent instances of one operation, with no numbered roles
    doc = repeated_reviews()
    stations = doc["workflows"]["feature"]["stations"]
    stations["accessibility"]["retry_limits"] = {"revise": returns}
    stations["copy"]["skills"] = ["skills.copy"]
    raw = yaml.safe_dump(doc)
    edited = blueprint.write(contracts.overlay(raw, {}), {})
    assert contracts.overlay(yaml.safe_dump(edited), {}) == contracts.overlay(raw, {})
    with local_workspace(tmp_path, Specialist) as (env, server, url):
        server.mode, server.reviewed = "pass", False
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Reviews", {
            ".gitignore": "junit.xml\n", "check.py": CHECK,
            "factory-interface.yaml": ("version: 1\nresources: {skills.copy: {path: copy.md}}\n"
                                       "actions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n"),
            "factory.yaml": raw, "copy.md": "COPY_POLICY",
        }, ["case.txt"])
        rid = core.start_run(project["id"], "Show the notice", project["factory_id"])["id"]
        run = core.get("runs", rid)
        sequence = ["verify", "design", "copy", "accessibility"]
        assert run["flow"]["required_passes"] == sequence
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        # WHEN the last specialist requests changes THEN revisit every review before delivery
        for stage in ["implement", *sequence] * (1 + returns):
            assert core.get("runs", rid)["cursor"] == stage
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.execute_stage(rid, stage)
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.checkpoint(rid, "advance", stage)
        saved = core.get("runs", rid)
        assert saved["transitions"][4]["remaining"] == 0
        if not returns:
            assert saved["state"] == "stopped" and not saved.get("delivery")
            return
        assert saved["state"] == "completed" and saved["rework"] == 1
        assert saved["delivery"]["sha"] == core.get("steps", saved["history"][-4])["result"]["verification_sha"]


@pytest.mark.parametrize("role", ["specify", "approval", "verify", "result"])
def test_shared_state_needs_one_owner(role):
    # GIVEN two stations claiming the same run-wide state THEN reject the ambiguity at import.
    doc = repeated_reviews()
    nodes = doc["workflows"]["feature"]["stations"]
    for key in ("design", "copy"):
        nodes[key]["role"] = role
    with pytest.raises(ValueError, match="Duplicate owner"):
        contracts.overlay(yaml.safe_dump(doc), {})


@pytest.mark.parametrize("limit", [{"revise": -1}, {"revise": 2}, {"revise": True}, {"pass": 1}, {"failed": 1}])
def test_local_limit_cannot_raise_workflow_limit_or_change_routes(limit):
    doc = repeated_reviews()
    doc["workflows"]["feature"]["stations"]["copy"]["retry_limits"] = limit
    with pytest.raises(ValueError, match="retry_limits"):
        contracts.overlay(yaml.safe_dump(doc), {})


def test_separate_build_steps_keep_their_ids_and_cannot_skip_a_review():
    from windmill_factory import feature_execution, feature_layout

    doc = repeated_reviews()
    feature = doc["workflows"]["feature"]
    nodes = feature["stations"]
    feature["start"] = "draft"
    nodes["draft"] = {"role": "implement", "kind": "agent", "on": {"pass": "implement", "failed": "stop"}}
    graph = feature_layout.resolve_feature(contracts.overlay(yaml.safe_dump(doc), {}), {})
    assert graph["resume"]["implementation"] == "draft"
    assert feature_execution.station_for(graph, "build") == "draft"
    assert graph["stations"]["draft"]["operation"] == graph["stations"]["implement"]["operation"] == "build"
    nodes["copy"]["on"]["revise"] = "accessibility"
    with pytest.raises(ValueError, match="skipped"):
        contracts.overlay(yaml.safe_dump(doc), {})


PIECES = """version: 1
workflows:
  feature:
    start: scope
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      scope:
        uses: approval
        on: {approve: notes, reject: stop}
      notes:
        uses: agent
        instructions: List the points to check.
        outputs: {memo: string}
        on: {pass: forward, failed: stop}
      forward:
        uses: relay
        inputs: [notes.memo]
        outputs: {memo: string}
        on: {pass: prepare, failed: stop}
      prepare:
        uses: action
        inputs: [forward.memo]
        outputs: {memo: string}
        action: scripts.prepare
        on: {pass: implement, failed: stop}
      implement:
        uses: edit
        inputs: [prepare.memo]
        on: {pass: unit, failed: stop}
      unit:
        uses: verify
        checks: [checks.unit]
        on: {pass: browser, failed: implement}
      browser:
        uses: verify
        checks: [checks.test]
        on: {pass: signoff, failed: implement}
      signoff:
        uses: approval
        on: {approve: ship, revise: implement, reject: stop}
      ship:
        uses: deliver
        on: {pass: complete, failed: stop}
"""


def test_project_operations_in_git_and_multiple_decisions(tmp_path):
    from windmill_factory import blueprint, feature_execution

    # GIVEN the same approval and verification operations at different points in one graph
    class Notes(Boundaries):
        def model(self, messages):
            context = json.loads(messages[1]["content"])
            if context["station"] == "notes":
                result = {"status": "pass", "summary": "Ready", "outputs": {"memo": "Check the notice"}}
                return {"role": "assistant", "content": json.dumps(result)}
            if context["station"] == "implement":
                self.server.received.append(context["inputs"].get("prepare.memo"))
            return super().model(messages)

    doc = contracts.overlay(PIECES, {})
    restored = blueprint.write(doc, {})
    assert restored["workflows"]["feature"]["stations"]["unit"]["uses"] == "verify"
    assert contracts.overlay(yaml.safe_dump(restored), {}) == doc
    with local_workspace(tmp_path, Notes) as (env, server, url):
        server.received = []
        server.mode = "pass"
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Composable", {
            ".gitignore": "junit.xml\n", "check.py": CHECK,
            "factory-interface.yaml": """version: 1
actions:
  scripts.prepare: {argv: [python3, -c, "print('prepared')"]}
  checks.unit: {argv: [python3, -c, "assert open('case.txt').read() == 'pass'"]}
  checks.test: {argv: [python3, check.py], report: junit.xml}
""",
            "factory.yaml": PIECES,
        }, ["case.txt"])
        rid = core.start_run(project["id"], "Show the notice", project["factory_id"])["id"]
        run = core.get("runs", rid)
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        assert run["flow"]["required_passes"] == ["unit", "browser", "signoff", "ship"]

        def advance(stage, answer=None, stale=None):
            assert core.get("runs", rid)["cursor"] == stage
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            if answer:
                gate = execution.prepare_gate(rid, "station", stage)
                if stale:
                    with pytest.raises(execution.ActionError, match="outdated"):
                        execution.validate_decision(core.get("runs", rid), "approve", digest=stale)
                env.setenv("WM_JOB_ID", str(uuid.uuid4()))
                execution.consume_gate(rid, {"action": answer, "digest": gate["digest"],
                                             "feedback": "Correct the text" if answer == "revise" else ""},
                                       gate["gate_job_id"])
            else:
                execution.execute_stage(rid, stage)
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.checkpoint(rid, "advance", stage)
            if answer:
                return gate["digest"]

        # WHEN the second decision sends the work back THEN both checks repeat and approvals cannot be replayed
        digest = advance("scope", "approve")
        for stage in ("notes", "forward", "prepare", "implement", "unit", "browser"):
            advance(stage)
        assert server.received[0] == "Check the notice"
        rejected = advance("signoff", "revise", digest)
        for stage in ("implement", "unit", "browser"):
            advance(stage)
        advance("signoff", "approve", rejected)
        checked = core.get("runs", rid)
        assert not checked.get("approved_sha")
        assert feature_execution.verified_evidence(checked, "ship")["delivery"]["sha"]
        signed = core.get("steps", checked["history"][-1])
        valid = signed["result"]["digest"]
        signed["result"]["digest"] = digest
        core.put("steps", signed["id"], signed)
        with pytest.raises(ValueError, match="Approval does not match"):
            feature_execution.verified_evidence(checked, "ship")
        signed["result"]["digest"] = valid
        core.put("steps", signed["id"], signed)
        advance("ship")
        saved = core.get("runs", rid)
        assert saved["state"] == "completed" and saved["delivery"]["sha"]
        visits = [core.get("steps", step) for step in saved["history"]]
        assert [step["result"]["checks"][0]["action"] for step in visits if step["stage"] in ("unit", "browser")] == [
            "checks.unit", "checks.test", "checks.unit", "checks.test",
        ]


@pytest.mark.parametrize("change", ["unknown", "mixed", "bypass", "wrong_action", "no_checks", "mutate", "grant"])
def test_project_operations_reject_unsafe_combinations(change):
    # GIVEN a project-defined line THEN reject invalid capabilities and broken evidence before execution
    doc = factory_config.parse(PIECES)
    nodes = doc["workflows"]["feature"]["stations"]
    if change == "unknown":
        nodes["notes"]["uses"] = "run_shell"
    if change == "mixed":
        nodes["notes"]["role"] = "implement"
    if change == "bypass":
        nodes["scope"]["on"]["reject"] = "notes"
    if change == "wrong_action":
        nodes["prepare"]["action"] = "echo hello"
    if change == "no_checks":
        del nodes["unit"]["checks"]
    if change == "mutate":
        nodes["unit"]["on"]["pass"] = "rewrite"
        nodes["rewrite"] = {"uses": "edit", "on": {"pass": "browser"}}
    if change == "grant":
        nodes["notes"]["grants_approval"] = True
    with pytest.raises(ValueError):
        contracts.overlay(yaml.safe_dump(doc), {})


def test_no_station_id_selects_privileges(tmp_path):
    from windmill_factory import feature_execution, feature_layout

    # GIVEN familiar names assigned different operations WHEN compiling THEN only uses selects authority
    doc = {"version": 1, "workflows": {"feature": {"start": "implement", "stations": {
        "implement": {"uses": "agent", "on": {"pass": "result", "failed": "stop"}},
        "result": {"uses": "approval", "on": {"approve": "complete", "reject": "stop"}},
    }}}}
    graph = feature_layout.resolve_feature(contracts.overlay(yaml.safe_dump(doc), {}), {})
    assert graph["stations"]["implement"]["operation"] == "inspect"
    assert graph["stations"]["result"]["operation"] == "decision"
    assert "grants_approval" not in graph["stations"]["result"]
    assert graph["publish"]["mode"] == "none"
    assert feature_execution.model_write_workspace({"flow": graph}, "implement", tmp_path) is None
