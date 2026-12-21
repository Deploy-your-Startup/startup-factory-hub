"""Several complete lines in one startup: each order, retry and process change keeps its own line."""

import json
import uuid

import pytest
import yaml

from test_process_files import connected as connected_fixture, commit
from test_verification_evidence import Boundaries, CHECK, connect_project, local_workspace
from windmill_factory import (
    actions, blueprint, coach, contracts, core, execution, factory_config, factory_views, line_review, process_files, store,
)

connected = connected_fixture

FEATURE = """  feature:
    start: implement
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      implement: {kind: agent, on: {pass: verify, failed: stop}}
      verify: {kind: script, checks: [checks.test], on: {pass: review, failed: implement}}
      review: {kind: agent, on: {pass: complete, revise: implement, questions: implement, failed: stop}}
"""
BUGFIX = """  bugfix:
    # Small corrections do not need a second opinion.
    label: Quick repair
    start: fix
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      fix: {role: implement, kind: agent, on: {pass: prove, failed: stop}}
      prove: {role: verify, kind: script, checks: [checks.test], on: {pass: complete, failed: fix}}
"""
GATE = """  gate:
    start: scope
    stations:
      scope: {uses: changed_files, paths: [case.txt], on: {matched: complete, unmatched: stop, failed: stop}}
"""
CALL = """    routing:
      start: call
      stations:
        call: {uses: workflow, workflow: gate, on: {completed: publish, failed: stop}}
"""
BOTH = "version: 1\nworkflows:\n" + FEATURE + BUGFIX
INTERFACE = "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n"


def resolve(raw, name=None):
    return contracts.overlay(raw, core.FLOW, name)


def test_lines_resolve_on_their_own_and_feature_stays_the_default():
    alone = resolve("version: 1\nworkflows:\n" + FEATURE)
    assert resolve(BOTH) == resolve(BOTH, "feature") == alone and "workflow_id" not in alone
    bugfix = resolve(BOTH, "bugfix")
    assert bugfix["workflow_id"] == "bugfix" and bugfix["name"] == "Quick repair"
    assert set(bugfix["stations"]) == {"fix", "prove"}
    # The engine must not need the name feature.
    only = "version: 1\nworkflows:\n" + BUGFIX
    assert resolve(only) == bugfix
    assert process_files.line_names(only) == ["bugfix"]


def test_shared_delivery_workflow_is_not_a_line():
    raw = "version: 1\nworkflows:\n" + FEATURE + CALL + BUGFIX + CALL + GATE
    assert process_files.line_names(raw) == ["feature", "bugfix"]
    assert resolve(raw)["routing"]["workflows"] == resolve(raw, "bugfix")["routing"]["workflows"]
    # A line sees only what it calls.
    one = "version: 1\nworkflows:\n" + FEATURE + BUGFIX + CALL + GATE
    assert "routing" not in resolve(one)
    assert set(resolve(one, "bugfix")["routing"]["workflows"]) == {"gate"}


@pytest.mark.parametrize("raw,name,message", [
    (BOTH, "absent", "no line named absent. Available: feature, bugfix"),
    (BOTH, "discovery", "no line named discovery"),
    (BOTH.replace("bugfix:", "Bug Fix:"), None, "Invalid or reserved line name"),
    (BOTH.replace("bugfix:", "publish:"), None, "Invalid or reserved line name"),
    (BOTH.replace("Quick repair", "''"), "bugfix", "line label"),
    (BOTH.replace("start: fix", "start: gone"), "bugfix", "gone"),
    ("version: 1\nworkflows: {}\n", None, "at least one complete line"),
    ("version: 1\nworkflows:\n" + BUGFIX + CALL.replace("gate", "integration"), "bugfix", "Only the feature line"),
    ("version: 1\nextends: hub\nworkflows: {feature: {}}\n", "bugfix", "Replace the inherited workflow"),
])
def test_invalid_lines_name_the_problem(raw, name, message):
    with pytest.raises(ValueError, match=message):
        resolve(raw, name)


class Worker(Boundaries):
    def model(self, messages):
        # The stand-in edits at implement. This line calls the same work fix.
        context = json.loads(messages[1]["content"])
        if context["station"] == "fix":
            context["station"] = "implement"
        return super().model([messages[0], {**messages[1], "content": json.dumps(context)}, *messages[2:]])


def test_order_and_retry_keep_their_line(tmp_path):
    with local_workspace(tmp_path, Worker) as (env, server, url):
        server.mode = "pass"
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Lines", {
            ".gitignore": "junit.xml\n", "check.py": CHECK, "factory-interface.yaml": INTERFACE,
        }, ["case.txt"])
        repo = tmp_path / "project"
        (repo / "factory.yaml").write_text(BOTH)
        commit(repo)
        store.invalidate()
        factory = project["factory_id"]
        # GIVEN two lines WHEN one order names bugfix THEN only its stations run
        assert set(core.start_run(project["id"], "Default", factory)["configuration"]["flow"]["stations"]) == {
            "implement", "verify", "review"}
        public = actions.new_run(actions.NewRun(factory_id=factory, project_id=project["id"], task="Fix it", workflow="bugfix"))
        run = core.get("runs", public["id"])
        assert run["flow"]["workflow_id"] == "bugfix"
        assert actions.run_summary(public)["configuration"]["flow"]["workflow_id"] == "bugfix"
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.fail_run(run["id"], "timeout")
        # WHEN retrying THEN the attempt stays on bugfix and reaches a verified local result
        retry = core.retry_run(run["id"])
        saved = core.get("runs", retry["id"])
        assert core.workflow_of(saved) == "bugfix" and set(saved["flow"]["stations"]) == {"fix", "prove"}
        env.setenv("WM_ROOT_FLOW_JOB_ID", saved["windmill_job_id"])
        for stage in ("fix", "prove"):
            assert core.get("runs", saved["id"])["cursor"] == stage
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.execute_stage(saved["id"], stage)
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.checkpoint(saved["id"], "advance", stage)
        saved = core.get("runs", saved["id"])
        assert saved["state"] == "completed"
        assert saved["delivery"]["sha"]
        # Recurring findings are grouped by line.
        assert line_review.key(saved) != line_review.key({**saved, "flow": {}})
        # A removed line stops a retry. It never falls back to another process.
        (repo / "factory.yaml").write_text("version: 1\nworkflows:\n" + FEATURE)
        commit(repo)
        store.invalidate()
        with pytest.raises(ValueError, match="no line named bugfix"):
            core.start_run(project["id"], "Again", factory, workflow="bugfix")
        with pytest.raises(ValueError, match="no line named bugfix"):
            core.start_run(project["id"], "Again", factory, retry_source=saved)


def write(root, raw):
    (root / "alpha" / "factory.yaml").write_text(raw)
    commit(root / "alpha")
    store.invalidate()


def apply_preview(current, content, workflow):
    request = actions.FactoryEdit(revision=current["revision"], process_scope="startup", preview=True, content=content)
    preview = actions.edit_factory_config(request, "alpha", workflow)
    request.process_digest, request.preview = preview["process_change"]["digest"], False
    return actions.edit_factory_config(request, "alpha", workflow)


def test_order_needs_a_choice_without_a_feature_line(connected):
    _, root = connected
    write(root, "version: 1\nworkflows:\n" + BUGFIX + BUGFIX.replace("bugfix:", "content:"))
    with pytest.raises(ValueError, match="Choose a line for this order: bugfix, content"):
        core.start_run("alpha", "Which one", "alpha")


def test_editor_changes_one_line_and_keeps_the_other(connected):
    _, root = connected
    write(root, "version: 1\nworkflows:\n" + FEATURE + CALL + BUGFIX + CALL + GATE)
    other = factory_config.read("alpha")
    current = factory_config.read("alpha", "bugfix")
    assert current["workflows"] == ["feature", "bugfix"] and current["revision"] != other["revision"]
    flow = factory_config.parse(current["content"])
    flow["stations"]["fix"]["instructions"] = "Reproduce the defect first"
    apply_preview(current, yaml.safe_dump(flow), "bugfix")
    saved = factory_config.parse(factory_config.read("alpha", "bugfix")["content"])
    assert saved["stations"]["fix"]["instructions"] == "Reproduce the defect first"
    assert factory_config.parse(factory_config.read("alpha")["content"]) == factory_config.parse(other["content"])

    # WHEN a station model is chosen THEN it applies to the named line
    current = factory_config.read("alpha", "bugfix")
    request = actions.StationModel(revision=current["revision"], workflow="bugfix", effort="high", preview=True)
    preview = actions.station_model("alpha", "fix", request)
    request.preview, request.process_digest = False, preview["process_change"]["digest"]
    actions.station_model("alpha", "fix", request)
    assert factory_config.parse(factory_config.read("alpha", "bugfix")["content"])["stations"]["fix"]["effort"] == "high"
    assert factory_config.parse(factory_config.read("alpha")["content"]) == factory_config.parse(other["content"])

    # WHEN one line changes a shared delivery workflow in an unusable way THEN nothing is written
    flow = factory_config.parse(factory_config.read("alpha", "bugfix")["content"])
    flow["workflow_id"] = "renamed"
    with pytest.raises(ValueError):
        process_files.prepare("alpha", yaml.safe_dump(flow))


def test_view_lists_every_line_and_isolates_an_invalid_one(connected):
    _, root = connected
    write(root, BOTH.replace("prove, failed", "gone, failed"))
    active = [core.get("factories", "alpha")]
    view, = factory_views.views(active, {}, actions.factory_view, initial=False)
    assert view["workflow"] == "feature" and not view["contract_error"]
    feature, bugfix = view["lines"]
    assert feature["effective"]["start"] == "implement"
    assert "gone" in bugfix["contract_error"] and not bugfix["effective"]["stations"]
    # A single line keeps the previous response shape.
    write(root, "version: 1\nworkflows:\n" + FEATURE)
    view, = factory_views.views(active, {}, actions.factory_view, initial=False)
    assert "lines" not in view and view["workflow"] == "feature"


def test_chat_proposal_belongs_to_one_line(connected):
    server, root = connected
    write(root, BOTH)
    server.proposal = {"reply": "Prepared.", "patch": {"stations": {"fix": {"instructions": "Start with a failing test"}}}}
    session = coach.discuss("Always reproduce it", factory_id="alpha", workflow="bugfix")
    assert not session["proposal"]["error"] and session["workflow"] == "bugfix"
    assert coach.latest(factory_id="alpha", workflow="bugfix")["id"] == session["id"]
    assert coach.latest(factory_id="alpha", workflow="feature") is None
    with pytest.raises(ValueError, match="another"):
        coach.discuss("And now", factory_id="alpha", session_id=session["id"], workflow="feature")
    with pytest.raises(ValueError, match="another line"):
        core.start_run("alpha", "Try", "alpha", coach_session=session["id"],
                       proposal_id=session["proposal"]["id"], workflow="feature")
    before = factory_config.read("alpha")["content"]
    coach.apply(session["id"], session["proposal"]["id"])
    saved = factory_config.parse(factory_config.read("alpha", "bugfix")["content"])
    assert saved["stations"]["fix"]["instructions"] == "Start with a failing test"
    assert factory_config.read("alpha")["content"] == before


def test_round_trip_keeps_label_and_name():
    graph = resolve(BOTH, "bugfix")
    document = blueprint.write(graph, {})
    assert document["workflows"]["bugfix"]["label"] == "Quick repair"
    assert resolve(yaml.safe_dump(document), "bugfix") == graph


def test_shipped_example_offers_two_valid_lines():
    raw = (core.ROOT / "examples/lines/factory.yaml").read_text()
    assert process_files.line_names(raw) == ["feature", "bugfix"]
    assert resolve(raw)["name"] == "New feature"
    assert resolve(raw, "bugfix")["stations"]["fix"]["role"] == "implement"


def test_automatic_pairing_ignores_other_lines_but_an_owner_may_select_them(tmp_path):
    from test_linked_lines import LinkedBoundaries, action, enable, project_with_provider, replay_completion
    from test_verification_evidence import run_checks

    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        project = project_with_provider(tmp_path, server, url)
        repo = tmp_path / "source"
        document = yaml.safe_load((repo / "factory.yaml").read_text())
        document["workflows"]["bugfix"] = json.loads(json.dumps(document["workflows"]["feature"]))
        (repo / "factory.yaml").write_text(yaml.safe_dump(document))
        commit(repo)
        store.invalidate()
        factory = project["factory_id"]
        enable(factory, automatic=True)

        def finish(name, line):
            started = core.start_run(project["id"], name, factory, workflow=line)
            run = run_checks(started, name, server, env)["run"]
            replay_completion(run, env)
            return run

        # GIVEN unattended pairing WHEN two repairs finish THEN nothing is combined
        repairs = [finish(name, "bugfix") for name in ("first", "second")]
        saved = action("read_linked_line", factory)["data"]
        assert saved["pending_count"] == 0 and server.integration_requests == []
        # WHEN the owner selects a checked repair and a feature THEN the integration line starts
        feature = finish("third", "feature")
        assert server.integration_requests == []
        started = action("start_linked_line", factory, value={"run_ids": [repairs[0]["id"], feature["id"]]})
        assert started.get("data"), started
        combined = core.get("runs", started["data"]["id"])
        assert core.workflow_of(combined) == "feature" and len(combined["run_inputs"]) == 2
