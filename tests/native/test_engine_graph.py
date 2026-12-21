"""Contract resolution and graph invariants at immutable project revisions."""

import shutil
import subprocess

import pytest
import yaml

from windmill_factory import contracts, core, factory_config, flow, line


def approved_edit(request, factory_id):
    from windmill_factory import actions

    request.preview = True
    preview = actions.edit_factory_config(request, factory_id)
    request.process_digest = preview["process_change"]["digest"]
    request.preview = False
    return actions.edit_factory_config(request, factory_id)


def test_two_checks_and_renamed_stations_resolve_in_execution_order(isolated_workspace):
    from windmill_factory import actions

    # GIVEN two check IDs and display names declared in a different order than their routes.
    source = core.ROOT / "tests/fixtures/engine-check"
    project = {"id": "search"}
    repo = core.mirror(project)
    shutil.copytree(source, repo)
    playbook = repo / "factory.yaml"
    document = factory_config.parse(playbook.read_text())
    stations = document["workflows"]["feature"]["stations"]
    stations["empty_state"]["on"]["pass"]["to"] = "hit_state"
    stations["hit_state"] = {
        "kind": "script",
        "role": "check",
        "label": "Check matches",
        "checks": ["checks.test"],
        "on": {"pass": {"to": "verify"}, "failed": {"to": "stop"}},
    }
    stations["implement"]["label"] = "Write code"
    stations["approval"] = {"label": "Confirm plan"}
    playbook.write_text(yaml.safe_dump(document, sort_keys=True))
    for args in (
        ("init", "-b", "main"),
        ("add", "."),
        ("-c", "user.name=Engine", "-c", "user.email=engine@example.invalid", "commit", "-m", "Two checks"),
    ):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    sha = core.git(repo, "rev-parse", "HEAD")

    # WHEN resolving the pinned contract and compiling it THEN labels never select a worker or a target.
    graph, interface = contracts.resolve(repo, sha, core.FLOW)
    keys = list(graph["stations"])
    assert keys[keys.index("implement") : keys.index("verify") + 1] == [
        "implement",
        "empty_state",
        "hit_state",
        "verify",
    ]
    assert graph["stations"]["implement"]["display"]["short"] == "Write code"
    assert graph["stations"]["approval"]["role"] == "approval"
    assert interface["station_actions"] == {
        "empty_state": ["checks.empty_state"],
        "hit_state": ["checks.test"],
        "verify": ["checks.test"],
    }
    dispatch = flow.definition({"flow": graph})["value"]["modules"][0]["value"]["modules"][1]["value"]
    by_id = {branch["modules"][0]["id"]: branch for branch in dispatch["branches"]}
    assert by_id["empty_state"]["summary"] == "Check empty state"
    assert by_id["approval"]["modules"][0]["suspend"]["user_auth_required"] is False
    assert by_id["hit_state"]["modules"][0]["value"]["path"].endswith("/execute_stage")

    # Editing the second inherited check preserves its project order without creating a reference to the first.
    project.update(sha=sha, source=str(repo), ref="main")
    core.put("projects", "search", project)
    core.put("factories", "search", {"id": "search", "name": "Search", "project_id": "search"})
    current = actions.read_factory_config("search", "hit_state")
    fragment = factory_config.parse(current["station_content"])
    fragment["label"] = "Check matches locally"
    updated = approved_edit(actions.FactoryEdit(
        revision=current["revision"], stage="hit_state", content=yaml.safe_dump(fragment),
    ), "search")
    stored = factory_config.parse(updated["content"])["stations"]
    assert stored["empty_state"]["checks"] == ["checks.empty_state"]
    assert stored["hit_state"]["label"] == "Check matches locally"
    effective = actions.read_factory_config("search")["effective"]["stations"]
    assert effective["implement"]["next"]["pass"] == "empty_state"
    assert effective["empty_state"]["next"]["pass"] == "hit_state"
    assert effective["hit_state"]["label"] == "Check matches locally"


def test_second_line_needs_no_feature_ids():
    # GIVEN a human and a script with their own roles WHEN compiling THEN both use the same dispatch.
    graph = {
        "engine": 1,
        "name": "Product experiment",
        "start": "observe",
        "limits": {"observations": 2},
        "stations": {
            "observe": {
                "role": "check",
                "kind": "script",
                "number": 1,
                "label": "Evaluate measurement",
                "advance": "pass",
                "outcomes": ["pass", "failed"],
                "next": {"pass": "choose", "failed": "choose"},
                "retry": {},
                "checks": ["checks.measurement"],
            },
            "choose": {
                "role": "decision",
                "kind": "human",
                "number": 2,
                "label": "Continue deciding",
                "advance": "approve",
                "outcomes": ["approve", "revise", "reject"],
                "next": {"approve": "complete", "revise": "observe", "reject": "stop"},
                "retry": {"revise": "observations"},
            },
        },
    }
    compiled = flow.definition({"flow": graph})
    branches = compiled["value"]["modules"][0]["value"]["modules"][1]["value"]["branches"]
    assert [branch["modules"][0]["id"] for branch in branches] == ["observe", "choose"]
    del graph["stations"]["choose"]["retry"]["revise"]
    with pytest.raises(ValueError, match="return path"):
        line.validate_graph(graph)
    graph["stations"]["choose"]["next"]["revise"] = "missing"
    with pytest.raises(ValueError, match="targets"):
        line.validate_graph(graph)


def test_compile_rejects_bypass_of_required_approval():
    graph = line.resolve_feature(factory_config.parse(core.CONFIG_PATH.read_text()), core.FLOW)
    graph["stations"]["specify"]["next"]["pass"] = "implement"
    with pytest.raises(ValueError, match="approval"):
        flow.definition({"flow": graph})


@pytest.mark.parametrize("source,outcome,target", [
    ("implement", "pass", "review"),
    ("verify", "pass", "result"),
    ("verify", "failed", "review"),
    ("review", "revise", "complete"),
])
def test_compile_rejects_incomplete_handoff(source, outcome, target):
    # GIVEN an approved feature WHEN a route skips evidence THEN no native flow is produced.
    graph = line.resolve_feature(factory_config.parse(core.CONFIG_PATH.read_text()), core.FLOW)
    graph["stations"][source]["next"][outcome] = target
    with pytest.raises(ValueError, match="(?i)mandatory"):
        flow.definition({"flow": graph})


def test_renamed_stations_keep_approved_candidate_recovery(tmp_path, monkeypatch):
    from copy import deepcopy

    from requirement_demo import WORKFLOW, environment, local_boundary, seed
    from windmill_factory import execution, store

    # GIVEN a project that names its human gate, checks and handoff independently.
    playbook = WORKFLOW + """    stations:
      owner_confirmation: {role: approval, label: Owner decides}
      regression_audit: {role: verify, label: Check regression}
      checked_commit: {role: result, label: Use checked commit}
"""
    with local_boundary() as (_, endpoint):
        for key, value in environment(tmp_path, endpoint).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setattr(core, "DATA", tmp_path)
        monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "state.lock"))
        store.invalidate()
        try:
            # WHEN the real workers run THEN approval and evidence are pinned to their real IDs.
            run = seed(tmp_path, endpoint, workflow=playbook)
            history = {visit["stage"]: visit for visit in core.run_steps(run["id"])}
            assert run["state"] == "completed" and not run["published"]
            assert history["owner_confirmation"]["result"]["digest"] == run["approval_digest"]
            check = history["regression_audit"]
            assert check["result"]["checks"][0]["revision"] == run["delivery"]["sha"]
            assert history["checked_commit"]["result"]["candidate_sha"] == run["delivery"]["sha"]

            # A retry starts at the renamed verifier. Stale approval cannot resume there.
            source = {**run, "project_paths": ["search.py", "test_search.py"]}
            retry = {**deepcopy(source), "id": "engine-retry", "messages": []}
            core.recover_verified_candidate(retry, source)
            assert retry["resume_verify"] and retry["prior_verification"]["step_id"] == check["id"]
            assert retry["messages"][0]["station"] == "owner_confirmation"
            execution.start_flow(retry)
            assert core.get("runs", retry["id"])["cursor"] == "regression_audit"
            stale = {**deepcopy(source), "messages": []}
            core.recover_verified_candidate(stale, {**source, "approval_digest": "stale"})
            assert not stale.get("resume_verify")

            # Checks that were cut off resume on the built commit, without claiming earlier evidence.
            build = history["implement"]
            cut_off = {**check, "state": "failed", "failure_code": "timeout",
                       "result": {"status": "failed", "summary": "The available time has run out."}}
            core.put("steps", check["id"], cut_off)
            stopped = {**source, "state": "stopped", "sha": check["input_sha"],
                       "history": source["history"][:source["history"].index(check["id"]) + 1]}
            assert stopped["history"][-2] == build["id"]

            def retried(attempt):
                result = {**deepcopy(attempt), "id": "retry-interrupted", "messages": []}
                for key in ("prior_verification", "resume_verify"):
                    result.pop(key, None)
                core.recover_verified_candidate(result, attempt)
                return result

            resumed = retried(stopped)
            assert resumed["resume_verify"] and resumed["sha"] == build["output_sha"]
            assert "prior_verification" not in resumed

            # A plan change, other code, a human stop or a real test failure never resumes.
            assert not retried({**stopped, "approval_digest": "stale"}).get("resume_verify")
            assert not retried({**stopped, "sha": run["approved_sha"]}).get("resume_verify")
            assert not retried({**stopped, "error": "Stopped by a human."}).get("resume_verify")
            core.put("steps", check["id"], {**cut_off, "failure_code": None, "result": {
                "status": "failed", "checks": [{"exit_code": 1}]}})
            assert not retried(stopped).get("resume_verify")
        finally:
            store.invalidate()


@pytest.fixture
def isolated_workspace(tmp_path, monkeypatch):
    from requirement_demo import environment, local_boundary
    from windmill_factory import store

    with local_boundary() as (_, endpoint):
        for key, value in environment(tmp_path, endpoint).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setattr(core, "DATA", tmp_path)
        monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "state.lock"))
        store.invalidate()
        try:
            yield endpoint
        finally:
            store.invalidate()


@pytest.mark.parametrize("rename", [False, True])
def test_raw_yaml_keeps_assigned_checks_and_renamed_hidden_handoff(isolated_workspace, rename):
    from windmill_factory import actions

    # GIVEN Git assigns a check, exposes it in the catalog, and disables publication.
    project = {"id": "search"}
    repo = core.mirror(project)
    shutil.copytree(core.ROOT / "tests/fixtures/engine-check", repo)
    interface = repo / "factory-interface.yaml"
    spec = factory_config.parse(interface.read_text())
    spec["actions"]["checks.empty_state"]["selectable"] = True
    interface.write_text(yaml.safe_dump(spec))
    playbook = repo / "factory.yaml"
    document = factory_config.parse(playbook.read_text())
    feature = document["workflows"]["feature"]
    feature["publish"]["mode"] = "none"
    feature["stations"].update({"review_it": {"role": "review"}, "ship_it": {"role": "result"}})
    playbook.write_text(yaml.safe_dump(document))
    for args in (
        ("init", "-b", "main"),
        ("add", "."),
        ("-c", "user.name=Engine", "-c", "user.email=engine@example.invalid", "commit", "-m", "Pinned checks"),
    ):
        core.git(repo, *args)
    project.update(sha=core.git(repo, "rev-parse", "HEAD"), source=str(repo), ref="main")
    from windmill_factory import store
    store.invalidate()
    core.put("projects", project["id"], project)
    core.put("factories", "search", {"id": "search", "name": "Search", "project_id": project["id"]})
    core.put("factories", "explicit", {"id": "explicit", "name": "Explicit", "project_id": project["id"]})

    # WHEN an inherited station is opened for editing THEN its raw YAML round-trips with the real ID.
    reviewer = actions.read_factory_config("search", "review_it")
    assert factory_config.parse(reviewer["station_content"])["next"]["pass"] == "ship_it"
    preview = actions.edit_factory_config(actions.FactoryEdit(
        revision=reviewer["revision"], stage="review_it", content=reviewer["station_content"], preview=True,
    ), "search")
    reloaded = preview["effective"]
    assert "ship_it" not in reloaded["stations"] and reloaded["stations"]["review_it"]["next"]["pass"] == "complete"

    # A raw YAML edit cannot substitute a different action for the project-assigned check.
    raw = factory_config.editable_flow(reviewer, project, "empty_state")
    raw["stations"]["empty_state"].pop("inherit_checks", None)
    raw["stations"]["empty_state"].pop("inherit_position", None)
    raw["stations"]["empty_state"]["checks"] = ["checks.test"]
    factory_config.validate_flow(raw)
    with pytest.raises(ValueError, match="check actions from the project contract"):
        contracts.snapshot(project, project["sha"], raw)


    # An unrelated budget edit must leave the inherited check under project control.
    current = actions.read_factory_config("search")
    saved = approved_edit(
        actions.FactoryEdit(revision=current["revision"], stage="implement", budget={"max_tokens": 2000}), "search"
    )
    stored = factory_config.parse(saved["content"])["stations"]
    assert stored["empty_state"]["checks"] == ["checks.empty_state"]
    assert stored["implement"]["next"]["pass"] == "empty_state"

    # A direct edit of the inherited check does retain its reference and local label.
    current = actions.read_factory_config("explicit", "empty_state")
    station = factory_config.parse(current["station_content"])
    station["label"] = "Edited locally"
    explicit = approved_edit(actions.FactoryEdit(
        revision=current["revision"], stage="empty_state", content=yaml.safe_dump(station),
    ), "explicit")
    explicit = approved_edit(actions.FactoryEdit(
        revision=explicit["revision"], content=yaml.safe_dump(factory_config.parse(explicit["content"]), sort_keys=True),
    ), "explicit")
    stored = factory_config.parse(explicit["content"])["stations"]["empty_state"]
    assert stored["checks"] == ["checks.empty_state"]
    document = factory_config.parse(playbook.read_text())
    feature = document["workflows"]["feature"]

    spec["actions"]["checks.empty_again"] = spec["actions"].pop("checks.empty_state")
    interface.write_text(yaml.safe_dump(spec))
    feature["stations"]["empty_state"]["checks"] = ["checks.empty_again"]
    playbook.write_text(yaml.safe_dump(document))
    core.git(repo, "add", ".")
    core.git(repo, "-c", "user.name=Engine", "-c", "user.email=engine@example.invalid", "commit", "-m", "Update project check")
    project.update(sha=core.git(repo, "rev-parse", "HEAD"), source=str(repo), ref="main")
    from windmill_factory import store
    store.invalidate()
    core.put("projects", project["id"], project)
    current = actions.read_factory_config("search")
    assert "contract_error" not in current
    assert current["effective"]["stations"]["implement"]["budget"] == {"max_tokens": 2000}
    assert current["harness"]["station_actions"]["empty_state"] == ["checks.empty_again"]
    assert actions.read_factory_config("explicit")["effective"]["stations"]["empty_state"]["label"] == "Edited locally"

    # The next project revision removes or renames the check. Only the explicit override requires a repair.
    old = feature["stations"].pop("empty_state")
    if rename:
        feature["stations"]["new_check"] = old
    else:
        del spec["actions"]["checks.empty_again"]
        interface.write_text(yaml.safe_dump(spec))
    feature["stations"]["implement"]["on"]["pass"]["to"] = "new_check" if rename else "verify"
    playbook.write_text(yaml.safe_dump(document))
    core.git(repo, "add", ".")
    core.git(repo, "-c", "user.name=Engine", "-c", "user.email=engine@example.invalid", "commit", "-m", "Change check ID")
    project.update(sha=core.git(repo, "rev-parse", "HEAD"), source=str(repo), ref="main")
    from windmill_factory import store
    store.invalidate()
    core.put("projects", project["id"], project)
    # Both factories read the same approved Git revision; no database overlay can revive the old check.
    for factory_id in ("search", "explicit"):
        editor = actions.read_factory_config(factory_id)
        assert "contract_error" not in editor
        assert "empty_state" not in editor["effective"]["stations"]
        assert ("new_check" in editor["effective"]["stations"]) == rename
        assert editor["effective"]["stations"]["implement"]["budget"] == {"max_tokens": 2000}


def test_native_record_gate_revalidates_measurement_before_accepting(isolated_workspace, monkeypatch):
    from windmill_factory import execution, product_experiment
    from windmill_factory.errors import ActionError

    # GIVEN a server-owned experiment and too few observations for a conclusion.
    project = {"id": "experiment", "name": "Experiment", "project_id": None}
    core.put("factories", project["id"], project)
    plan = product_experiment.Plan(
        hypothesis="Show an empty hint", audience="Search users", distribution="Search results",
        event="Refine the search", source="Local count", start="2026-01-01", end="2026-01-03",
        minimum=10, target=3,
    )
    run = product_experiment.start(project["id"], plan)
    rid = run["id"]
    monkeypatch.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
    monkeypatch.setenv("WM_JOB_ID", "observations-gate")
    gate = execution.prepare_gate(rid, "station", "record")
    with pytest.raises(ActionError, match="count"):
        execution.consume_gate(rid, {"action": "approve", "digest": gate["digest"], "feedback": "invalid"}, gate["gate_job_id"])
    observation = product_experiment.Observation(
        eventCount=1, sampleSize=2, source="Local count", recordedAt="2026-01-03",
    ).model_dump_json()
    execution.consume_gate(rid, {"action": "approve", "digest": gate["digest"], "feedback": observation}, gate["gate_job_id"])
    monkeypatch.setenv("WM_JOB_ID", "record-next")
    assert execution.advance(rid, "record")["target"] == "measure"
    monkeypatch.setenv("WM_JOB_ID", "measurement-job")
    assert execution.execute_stage(rid, "measure")["status"] == "pass"
    monkeypatch.setenv("WM_JOB_ID", "measurement-next")
    assert execution.advance(rid, "measure")["target"] == "choose"
    monkeypatch.setenv("WM_JOB_ID", "continuation-gate")
    later = execution.prepare_gate(rid, "station", "choose")

    # WHEN a native resume bypasses the Hub API THEN the fresh digest still cannot authorize continuation.
    with pytest.raises(ActionError, match="observation that can be evaluated"):
        execution.consume_gate(rid, {"action": "approve", "digest": later["digest"]}, later["gate_job_id"])
    assert core.get("runs", rid)["state"] == "awaiting_approval"


def test_legacy_opted_out_snapshot_keeps_effective_approval_authority():
    from copy import deepcopy

    # GIVEN a v1 attempt with publication disabled, created before execution capability metadata.
    raw = deepcopy(core.FLOW)
    raw["publish"]["mode"] = "none"
    current = line.resolve_feature(raw, core.FLOW)
    old = deepcopy(current)
    for key in ("policy", "retry_labels", "inactive_handoff"):
        del old[key]
    for station in old["stations"].values():
        station.pop("operation")
        station.pop("grants_approval", None)

    # WHEN comparing the exact same policy THEN the extra metadata alone cannot force a new plan.
    assert core.approval_configuration(current) == core.approval_configuration(old)
    current["stations"]["verify"]["operation"] = "relay_feedback"
    assert core.approval_configuration(current) != core.approval_configuration(old)
