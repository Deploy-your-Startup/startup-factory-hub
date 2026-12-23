"""Integration with the real local CLI, Git, worker, report storage and native action."""

import json
import sys
from pathlib import Path

import pytest

from requirement_demo import INTERFACE, PROJECT, RUN, TEST, WORKFLOW, environment, local_boundary, run_cli, seed
from windmill_factory import core, delivery, entry, store, worker


@pytest.fixture
def factory(tmp_path, monkeypatch):
    with local_boundary() as (boundary, endpoint):
        for key, value in environment(tmp_path, endpoint).items():
            monkeypatch.setenv(key, value)
        monkeypatch.setattr(core, "DATA", tmp_path)
        monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "state.lock"))
        store.invalidate()
        try:
            yield boundary, endpoint
        finally:
            store.invalidate()


def read(result):
    assert result.returncode == 0, result.stderr
    return json.loads(Path(result.stdout.strip()).read_text())


def test_green_search_and_open_empty_state(factory, tmp_path):
    boundary, endpoint = factory
    # GIVEN a real local worker ran the single search test and review passed
    run = seed(tmp_path, endpoint, legacy=True)
    assert run["state"] == "completed" and not run["published"]
    # The read-only credential cannot resolve provider or Git secrets in this boundary.
    boundary.records[store.record_path("runs", RUN)]["provider"]["api_key"] = "$var:f/factory/secret_model"
    boundary.records[store.record_path("projects", PROJECT)]["git_token"] = "$var:f/factory/secret_git"
    assert entry.call("run_evaluations", {"run_id": RUN}) == {"data": []}
    before = json.dumps(boundary.records, sort_keys=True)
    repo = core.mirror({"id": PROJECT})
    refs = core.git(repo, "show-ref")

    # WHEN the engineer reads the same run through the native action
    analysis = entry.call("run_engineer", {"run_id": RUN})["data"]
    assert analysis["current"]["assigned"] == 1
    assert analysis["current"]["unresolved"] == ["SEARCH-EMPTY"]
    assert analysis["current"]["total"] == 2
    assert analysis["current"]["policy_denials"] is None
    assert analysis["current"]["reported_usd"] is None
    assert analysis["previous"] is None and "secret_" not in json.dumps(analysis)
    assert entry.call("run_engineer", {"run_id": "../fixture"})["error"]["status"] == 404

    # WHEN the CLI evaluates the same run twice, once against the local model boundary
    first = read(run_cli())
    second = read(run_cli(endpoint, "fixture-evaluator"))

    # THEN checks and per-scenario judgments bind to the real delivery revision
    match, empty = second["scenarios"]
    assert second["revision"] == run["delivery"]["sha"] != run["sha"]
    assert second["approved_revision"] == run["approved_sha"]
    assert second["facts"]["checks"] == [{"action": "checks.test", "exit_code": 0}]
    assert second["facts"]["diff_files"] == 2
    assert (match["id"], empty["id"]) == ("SEARCH-MATCH", "SEARCH-EMPTY")
    assert (match["rule"]["verdict"], empty["rule"]["verdict"]) == ("linked", "open")
    assert (match["model"]["verdict"], empty["model"]["verdict"]) == ("supported", "open")
    (proof,) = match["rule"]["evidence"]
    assert proof == match["model"]["evidence"][0]
    assert proof["path"] == "test_search.py" and proof["line"] == 4
    assert proof["outcome"] == "PASSED" and proof["revision"] == second["revision"]
    assert empty["plan"]["line"] == 10 and empty["rule"]["evidence"] == []
    assert second["counts"]["rule"] == {"linked": 1, "supported": 0, "open": 1, "contradiction": 0, "unknown": 0}
    assert first["id"] != second["id"] and "model" not in first["scenarios"][0]
    assert entry.call("run_evaluations", {"run_id": RUN}) == {"data": [second, first]}
    assert entry.call("run_evaluations", {"run_id": "../fixture"})["error"]["status"] == 404
    assert json.dumps(boundary.records, sort_keys=True) == before
    assert core.git(repo, "show-ref") == refs


@pytest.mark.parametrize(
    ("model", "reason"),
    [
        ("fixture-invented", "missing or unsuitable evidence"),
        ("fixture-missing", "missing or unsuitable evidence"),
        ("fixture-error", "model evaluator failed"),
    ],
)
def test_unverifiable_model_judgment(factory, tmp_path, model, reason):
    # GIVEN a candidate with one verifiable scenario and one without evidence
    boundary, endpoint = factory
    seed(tmp_path, endpoint, legacy=True)
    before = json.dumps(boundary.records, sort_keys=True)
    # WHEN the model cites invented evidence, omits a citation or the service fails
    result = read(run_cli(endpoint, model))
    # THEN the model is unknown for both while the original evidence stays intact
    assert result["counts"]["rule"]["linked"] == result["counts"]["rule"]["open"] == 1
    assert result["counts"]["model"]["unknown"] == 2
    assert all(
        reason in row["model"]["reason"] and row["model"]["evidence"] == [] for row in result["scenarios"]
    )
    assert json.dumps(boundary.records, sort_keys=True) == before


def test_green_worker_without_retained_inventory(factory, tmp_path):
    # GIVEN a green run with JUnit counts but no verbose per-case output
    _, endpoint = factory
    seed(tmp_path, endpoint, verbose=False, legacy=True)
    # WHEN the run is evaluated THEN neither scenario can be traced to an execution record.
    report = read(run_cli())
    assert report["facts"]["checks"] == [{"action": "checks.test", "exit_code": 0}]
    assert not report["facts"]["complete_test_inventory"]
    assert report["counts"]["rule"]["unknown"] == 2


def test_invented_worker_source_and_stale_candidate(factory, tmp_path):
    # GIVEN a recorded worker visit but its per-test output refers to an absent Git path
    _, endpoint = factory
    run = seed(tmp_path, endpoint, legacy=True)
    step = core.get("steps", "fixture-verify")
    check = step["result"]["checks"][0]
    check["output"] = check["output"].replace(
        "test_search.py::test_scenario_search_match", "invented_test.py::test_scenario_search_match"
    )
    core.put("steps", step["id"], step)
    # WHEN evaluating, THEN the source claim is unknown even with a passing check.
    report = read(run_cli())
    assert report["scenarios"][0]["rule"]["verdict"] == "unknown"
    assert "test location" in report["scenarios"][0]["rule"]["reason"]
    # WHEN that receipt is also for an older candidate, THEN no per-scenario verdict relies on it.
    core.put("runs", RUN, {**run, "delivery": {"sha": run["base_sha"]}})
    report = read(run_cli())
    assert report["counts"]["rule"]["unknown"] == 2
    assert report["facts"]["checks"] == []


def test_retitled_delivery_keeps_the_evidence_of_the_checked_commit(factory, tmp_path):
    # GIVEN the pull request author's title became the message of the delivered commit
    _, endpoint = factory
    run = seed(tmp_path, endpoint, legacy=True)
    repo, checked = core.mirror({"id": PROJECT}), run["delivery"]["sha"]
    titled = delivery.retitle(repo, checked, "feat: explain the empty state")
    core.put("runs", RUN, {**run, "delivery": run["delivery"] | {"sha": titled, "verified_sha": checked}})
    # WHEN evaluating THEN the scenario evidence still refers to the commit the checks ran on
    report = read(run_cli())
    assert titled != checked == report["revision"] and report["counts"]["rule"]["linked"] == 1
    # AND a delivered commit with other content has no evidence
    core.put("runs", RUN, {**run, "delivery": run["delivery"] | {"sha": run["base_sha"], "verified_sha": checked}})
    report = read(run_cli())
    assert report["counts"]["rule"]["unknown"] == 2 and "checked commit" in report["facts"]["evidence_issue"]


def test_unfinished_and_unapproved_runs(factory, tmp_path):
    _, endpoint = factory
    run = seed(tmp_path, endpoint)
    original = entry.call("run_evaluations", {"run_id": RUN})
    # GIVEN an unfinished run WHEN opening its evaluation THEN both entry points deny it.
    core.put("runs", RUN, {**run, "state": "running"})
    assert run_cli().returncode == 1
    assert entry.call("run_evaluations", {"run_id": RUN})["error"]["status"] == 409
    # GIVEN no verifiable approval WHEN scoring THEN no scenarios are invented.
    core.put("runs", RUN, {**run, "approval_digest": "invalid"})
    report = read(run_cli())
    assert report["scenarios"] == [] and report["issue"]
    assert original == {"data": []}


def test_model_requires_local_endpoint(factory, tmp_path):
    _, endpoint = factory
    seed(tmp_path, endpoint)
    # GIVEN a non-loopback provider WHEN evaluating THEN the CLI rejects it before any request.
    result = run_cli("https://example.invalid", "fixture-evaluator")
    assert result.returncode == 1 and "loopback" in result.stderr
    assert entry.call("run_evaluations", {"run_id": RUN}) == {"data": []}


def test_structured_junit_receipt_and_mismatched_revision(factory, tmp_path):
    import xml.etree.ElementTree as ET

    # GIVEN a real worker wrote JUnit with one explicit scenario marker.
    _, endpoint = factory
    run = seed(tmp_path, endpoint)
    step = core.get("steps", "fixture-verify")
    (check,) = step["result"]["checks"]
    revision = run["delivery"]["sha"]
    report_path = "results.xml"
    xml = ET.parse(tmp_path / "jobs" / step["id"] / "candidate" / report_path)
    ids = sorted(
        prop.attrib["value"]
        for prop in xml.findall(".//testcase/properties/property[@name='factory.scenario']")
    )
    assert ids == ["SEARCH-MATCH"]

    assert "output" not in check
    assert check["scenario_ids"] == ids
    assert (check["revision"], check["report_status"]) == (revision, "passed")
    # WHEN evaluating, THEN one ID is traced to the action and the other remains open.
    report = read(run_cli(endpoint, "fixture-evaluator"))
    match, empty = report["scenarios"]
    assert report["facts"]["inventory_source"] == "junit-scenario-ids"
    assert (match["rule"]["verdict"], empty["rule"]["verdict"]) == ("linked", "open")
    assert match["rule"]["evidence"] == [
        {
            "kind": "junit-source",
            "revision": revision,
            "step_id": step["id"],
            "station": "verify",
            "action": "checks.test",
            "report_path": report_path,
            "scenario_id": "SEARCH-MATCH",
            "outcome": "PASSED",
            "path": "test_search.py",
            "line": 4,
            "test": "test_scenario_search_match",
        }
    ]
    assert match["model"]["verdict"] == "supported"
    # WHEN an existing receipt lacks its optional source coordinates, THEN its marker
    # remains visible and the criterion remains open without a source-backed finding.
    markers = {key: value for key, value in check.items() if key != "scenario_sources"}
    core.put("steps", step["id"], {**step, "result": {**step["result"], "checks": [markers]}})
    bare, _ = read(run_cli())["scenarios"]
    assert bare["rule"]["verdict"] == "open"
    assert bare["rule"]["evidence"][0]["kind"] == "junit-marker"
    assert "path" not in bare["rule"]["evidence"][0]
    # WHEN source coordinates identify the wrong function or an unsafe path, THEN no source is linked.
    (source,) = check["scenario_sources"]
    for location in [{"line": 2}, {"path": "invented_test.py"}, {"path": "../test_search.py"}]:
        invalid = {**check, "scenario_sources": [source | location]}
        core.put("steps", step["id"], {**step, "result": {**step["result"], "checks": [invalid]}})
        match, _ = read(run_cli(endpoint, "fixture-evaluator"))["scenarios"]
        assert match["rule"]["verdict"] == "unknown"
        assert "JUnit test location" in match["rule"]["reason"]
        assert match["rule"]["evidence"] == bare["rule"]["evidence"]
        assert match["model"]["verdict"] == "unknown"
    # WHEN the JUnit receipt belongs to a different commit, THEN its IDs give no positive judgment.
    check["revision"] = run["base_sha"]
    core.put("steps", step["id"], {**step, "result": {**step["result"], "checks": [check]}})
    assert read(run_cli())["counts"]["rule"]["unknown"] == 2


@pytest.mark.parametrize(
    ("publication", "extra_report"),
    [("local", True), ("none", True), ("local", False)],
)
def test_evaluates_latest_check_stations_after_review_retry(factory, tmp_path, publication, extra_report):
    _, endpoint = factory
    # GIVEN each scenario is executed by a different action in the frozen line.
    extra_action = (
        """  checks.empty:
    argv: [python3, -m, pytest, -v, -k, scenario_search_empty, --junitxml=empty.xml]
    report: empty.xml
"""
        if extra_report
        else """  checks.empty:
    argv: [python3, -m, pytest, -v, -k, scenario_search_empty]
"""
    )
    run = seed(
        tmp_path, endpoint,
        workflow=WORKFLOW.replace("mode: local", f"mode: {publication}") + """    stations:
      acceptance_gate: {role: approval}
      audited: {role: verify}
      implement: {on: {pass: {to: search_browser}}}
      search_browser:
        role: check
        kind: script
        label: Other check station
        checks: [checks.empty]
        on: {pass: {to: audited}, failed: {to: rework}}
""",
        interface=INTERFACE.replace("-v,", "-v, -k, scenario_search_match,") + extra_action,
        test=TEST + """

def test_scenario_search_empty(record_property):
    record_property("factory.scenario", "SEARCH-EMPTY")
    assert isinstance(search(["Pear", "Apple"], "Plum"), list)
""",
        rework_once=True,
    )
    # WHEN scoring the completed run THEN only current visits are cited after the review retry.
    report = read(run_cli())
    match, empty = report["scenarios"]
    assert [ref["step_id"] for ref in match["rule"]["evidence"]] == ["fixture-audited-retry"]
    earlier = core.get("steps", "fixture-search_browser")
    current = core.get("steps", "fixture-search_browser-retry")
    expected = current["result"]["verification_sha"]
    assert match["rule"]["verdict"] == "linked"
    assert report["counts"]["rule"]["supported"] == 0
    assert report["facts"]["complete_test_inventory"] is extra_report
    if extra_report:
        # A source-backed passing assertion checks a list type. The intended message stays unproven.
        (proof,) = empty["rule"]["evidence"]
        assert proof["step_id"] == "fixture-search_browser-retry"
        assert proof["revision"] == expected
        assert empty["rule"]["verdict"] == "linked"
        assert proof["kind"] == "junit-source"
    else:
        assert empty["rule"]["verdict"] == "unknown"
        assert empty["rule"]["evidence"] == []
        # A visual receipt still has to pass. It supplies no test cases of its own.
        run["harness"]["actions"]["checks.empty"]["evidence"] = {
            "screenshots": [{"before": "old.png", "after": "new.png", "label": "Search"}]
        }
        core.put("runs", run["id"], run)
        assert not read(run_cli())["facts"]["complete_test_inventory"]
        current["result"]["checks"][0]["screenshots"] = {"old.png": "a" * 64, "new.png": "b" * 64}
        core.put("steps", current["id"], current)
        separate = read(run_cli())
        assert separate["facts"]["complete_test_inventory"]
        assert separate["counts"]["rule"]["linked"] == 1
    if publication == "local":
        assert report["revision"] == expected == run["delivery"]["sha"] == earlier["result"]["verification_sha"]
    else:
        assert not run.get("delivery") and report["revision"] != expected
    # A missing receipt fails closed even when the previous round tested the identical Git commit.
    core.put("steps", current["id"], {**current, "result": {**current["result"], "checks": []}})
    unavailable = read(run_cli())
    assert unavailable["counts"]["rule"]["unknown"] == 2
    assert unavailable["facts"]["evidence_issue"]


def test_historical_failure_before_assertion_is_unknown(factory, tmp_path, monkeypatch):
    # GIVEN a completed fixture with immutable approval and result, replay the identical Git tree
    # with a synthetic environment that triggers a setup exception before the behavior assertion.
    boundary, endpoint = factory
    test = "import os\n" + TEST.replace(
        "    assert search(", '    if os.getenv("SEARCH_DEMO_FAIL"):\n        raise RuntimeError("fixture setup")\n'
        '    assert search('
    )
    run = seed(tmp_path, endpoint, test=test)
    step = core.get("steps", "fixture-verify")
    monkeypatch.setenv("SEARCH_DEMO_FAIL", "1")
    argv = [sys.executable, "-m", "pytest", "-v"]
    harness = {**run["harness"], "actions": {"checks.test": {"argv": argv}}}
    candidate = tmp_path / "jobs" / step["id"] / "candidate"
    failed = worker.main(
        {
            "stage": "verify",
            "workdir": str(candidate),
            "command_timeout": 20,
            "harness": harness,
            "verification_sha": run["delivery"]["sha"],
        },
        None,
    )
    assert failed["checks"][0]["exit_code"] == 1
    if "output" not in failed["checks"][0]:
        import subprocess

        replay = subprocess.run(argv, cwd=candidate, text=True, capture_output=True)
        assert replay.returncode == 1
        failed["checks"] = [
            {"action": "checks.test", "exit_code": replay.returncode, "output": replay.stdout}
        ]
    core.put("steps", step["id"], {**step, "result": {**failed, "delivery": step["result"]["delivery"]}})
    historical_flow = {key: value for key, value in run["flow"].items() if key != "engine"}
    core.put("runs", RUN, {**run, "flow": historical_flow, "harness": harness})
    before = json.dumps(boundary.records, sort_keys=True)
    # WHEN scoring the recorded failure THEN the failed test is visible and the behavior remains unknown.
    report = read(run_cli(endpoint, "fixture-evaluator"))
    match = report["scenarios"][0]
    assert match["rule"]["verdict"] == "unknown"
    assert match["rule"]["evidence"][0]["outcome"] == "FAILED"
    assert match["rule"]["evidence"][0]["path"] == "test_search.py"
    assert match["model"]["verdict"] == "unknown" and match["model"]["evidence"] == []
    assert before == json.dumps(boundary.records, sort_keys=True)


def test_review_question_rechecks_before_handoff(factory, tmp_path):
    boundary, endpoint = factory
    boundary.review_question = {"status": "questions", "questions": ["Which images?"]}
    run = seed(tmp_path, endpoint, clarify=True)
    assert run["state"] == "completed"
    assert run["history"][-4:] == ["fixture-ask", "fixture-verify-after-answer", "fixture-review", "fixture-result"]
    assert entry.call("run_engineer", {"run_id": RUN})["data"]["current"]["assigned"] == 1


def test_engineer_counts_only_same_order_ancestors(factory, tmp_path):
    boundary, endpoint = factory
    run = seed(tmp_path, endpoint)
    records = boundary.records
    records[store.record_path("runs", RUN)].update(order_id="root", parent_run_id="retry", human_events=[])
    for key, parent in [("retry", "root"), ("root", "other")]:
        records[store.record_path("runs", key)] = dict(
            run, id=key, parent_run_id=parent, order_id="root", stage="review", state="stopped", human_events=[{}]
        )
    records[store.record_path("runs", "other")] = dict(run, id="other", order_id="other")
    report = entry.call("run_engineer", {"run_id": RUN})["data"]
    assert report["history"] == {"attempts": 3, "stops": {"review": 2}, "decisions": 2, "partial": True}
    assert report["current"]["marked"] == 1
    assert "review" in report["findings"][0]


def test_channel_engineer_for_stopped_agent(factory, tmp_path):
    from windmill_factory import channels, requirement_evaluation

    # GIVEN a saved plan and an agent stop before verification
    boundary, endpoint = factory
    seed(tmp_path, endpoint)
    run = boundary.records[store.record_path("runs", RUN)]
    run.update(state="stopped", stage="implement", history=[], delivery=None,
               previous={"error_kind": "turn_limit", "summary": "private detail"})
    run["flow"]["stations"]["implement"] = {"kind": "agent", "agent_turns": 17}
    before = json.dumps(run)
    # WHEN a channel requests a diagnosis, THEN it uses the local limit and no raw failure details
    message = " ".join(channels.stopped_report(run))
    assert "17 model calls" in message and "private detail" not in message
    assert "coverage unconfirmed" in message
    assert json.dumps(run) == before
    with pytest.raises(requirement_evaluation.ActionError):
        requirement_evaluation.require_run(RUN)


def test_engineer_measures_resumed_work_without_crossing_project_or_trial_boundaries(factory, tmp_path):
    from windmill_factory import usage

    # GIVEN a completed Git-backed run, an interrupted model request and a fallback
    boundary, endpoint = factory
    seed(tmp_path, endpoint)
    records = boundary.records
    run = records[store.record_path("runs", RUN)]
    run["flow"]["benchmark"] = {"tasks": {"search": run["task"]}, "scorers": {"max_retries": 0, "max_tokens": 500}}
    step = records[store.record_path("steps", "fixture-implement")]
    step.update(recovery={"reason": "capacity", "queued": 3, "started": 14}, redeliveries=2)
    folder = tmp_path / "jobs" / step["id"] / "usage"
    usage.measure(folder, {"model": "alias"}, usage.CATALOG, lambda: {
        "model": "gpt-5.4", "usage": {"input_tokens": 42, "output_tokens": 11},
    }, retry="capacity")
    for key, fields in [("other", {"project_id": "unrelated"}), ("outside", {"factory_id": "unrelated"}),
                        ("trial", {"engineer_source": RUN}), ("earlier", {"order_id": RUN})]:
        records[store.record_path("runs", key)] = dict(run, id=key, history=[], **fields)
    # WHEN the native Engineer action reads receipts THEN partial costs never become savings
    result = entry.call("run_engineer", {"run_id": RUN})["data"]
    station = result["current"]["stations"]["implement"]
    assert station["reported"]["gpt-5.4"] == station["requested"]["alias"] == 1
    assert station["retries"] == {"capacity": 1, "worker_redelivery": 2}
    assert station["retry_wait"] == 11 and station["continuation"]["total"] == 53
    assert result["order"]["attempts"] == 2
    version = result["versions"][result["current"]["configuration"]]
    assert version["attempts"] == 2
    assert version["scores"]["max_retries"] == {"threshold": 0, "measured": 1, "passed": 0}
    assert version["scores"]["max_tokens"]["measured"] == 0
    benchmark = result["benchmark"]
    case = benchmark["tasks"]["search"]
    assert case["selected"] and case["attempts"] == 3 and case["trials"] == 1
    assert case["run"] == "trial" and case["source"] == RUN
    assert case["baseline"]["max_retries"]["value"] == 3
    assert benchmark["current"]["max_tokens"]["pass"] is None
    assert benchmark["current"]["max_retries"]["pass"] is False
    assert "changes" not in benchmark
    # WHEN only the approved plan differs THEN show scores without computing a delta
    trial = records[store.record_path("runs", "trial")]
    trial["approval_digest"] = "different"
    comparison = entry.call("run_engineer", {"run_id": "trial"})["data"]["benchmark"]
    assert "previous" in comparison and "changes" not in comparison
