"""Git-backed orders pass named data through real check and feedback stations."""

import json
import uuid

import pytest

from test_verification_evidence import Boundaries, CHECK, approve_order, connect_project, local_workspace
from windmill_factory import core, execution, feature_execution, station_outputs

LINE = """version: 1
workflows:
  feature:
    start: specify
    limits: {plan_revisions: 3, rework: 3, agent_turns: 30, step_seconds: 900}
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      specify:
        crew: pair
        refinement: Draft the brief.
        draft_action: Create specification
        kind: agent
        on: {pass: approval, questions: specify, failed: stop}
      approval:
        kind: human
        on: {approve: implement, revise: specify, reject: stop}
      implement:
        kind: agent
        inputs: [rework.findings, check_repair.findings]
        outputs: {scenario_tests: object}
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        inputs: [implement.scenario_tests]
        outputs: {scenario_tests: object, findings: array}
        checks: [checks.test]
        on: {pass: review, failed: check_repair}
      review:
        kind: agent
        inputs: [verify.scenario_tests]
        outputs: {decisions: array, findings: array}
        validate_outputs: scripts.validate
        on: {pass: result, revise: rework, questions: verify, failed: stop}
      result:
        kind: script
        on: {pass: complete, failed: stop}
      rework:
        kind: script
        inputs: [review.findings, repair.review]
        outputs: {findings: array}
        on: {pass: implement, failed: stop}
      check_repair:
        kind: script
        role: rework
        inputs: [verify.findings, repair.check]
        outputs: {findings: array}
        on: {pass: implement, failed: stop}
"""

FINDING = {
    "rule": "decision",
    "file": "case.txt",
    "problem": "Missing verdict",
    "fix": "Check the empty state",
}


class Reviewer(Boundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        response = super().model(messages)
        if "content" not in response:
            return response
        result = json.loads(response["content"])
        if context["station"] == "implement":
            self.server.builds.append(context["inputs"])
            result["outputs"] = {"scenario_tests": {"EMPTY": {"file": "test.py", "name": self.server.mode}}}
        if context["station"] == "review":
            self.server.reviews.append(context["inputs"])
            result["outputs"] = {"decisions": [] if len(self.server.reviews) == 1 else ["ok"], "findings": []}
            if len(self.server.reviews) == 2:
                result = {"status": "questions", "summary": "Clarify", "questions": ["Which state?"]}
        response["content"] = json.dumps(result)
        return response


def test_checked_outputs(tmp_path):
    # GIVEN a script gate between the producer and the reviewer
    with local_workspace(tmp_path, Reviewer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.builds, server.reviews = [], []
        project = connect_project(
            tmp_path / "project",
            "Named outputs",
            {
                ".gitignore": "junit.xml\n",
                "check.py": CHECK,
                "validate.py": "import json,sys\nprint(json.dumps([] if json.load(open(sys.argv[1]))['decisions'] "
                f"else [{FINDING!r}]))\n",
                "review.md": "Review repair policy.",
                "check.md": "Check repair policy.",
                "factory-interface.yaml": """version: 1
resources:
  repair.review: {path: review.md}
  repair.check: {path: check.md}
actions:
  checks.test: {argv: [python3, check.py], report: junit.xml}
  scripts.validate: {argv: [python3, validate.py]}
""",
                "factory.yaml": LINE,
            },
            ["case.txt"],
        )
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)
        server.mode = "pass"
        station("implement")
        assert station("verify")["status"] == "pass"
        # WHEN the model says pass but omits the decision THEN the script forces repair.
        review = station("review")
        assert review["status"] == "revise"
        assert review["outputs"]["findings"] == [FINDING]
        assert station("rework")["outputs"] == {"findings": [FINDING]}
        server.mode = "failed"
        station("implement")
        assert server.builds == [{}, {"rework.findings": [FINDING], "repair.review": "review.md"}]
        # WHEN the next check fails THEN no stale mapping or review is forwarded.
        failed = station("verify")
        server.failed_revision = failed["checks"][0]["revision"]
        assert failed["status"] == "failed"
        assert set(failed["outputs"]) == {"findings"}
        repair = station("check_repair")
        assert repair["outputs"]["findings"][0]["rule"] == "checks.test"
        assert "DEMO-" not in json.dumps(repair)
        server.mode = "pass-repaired"
        station("implement")
        assert server.builds[-1] == {
            "check_repair.findings": repair["outputs"]["findings"], "repair.check": "check.md",
        }
        checked = station("verify")
        # A question retries verification on this build, even after earlier repairs.
        assert station("review")["status"] == "questions"
        rid = run["id"]
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        gate = execution.prepare_gate(rid, "questions", "review")
        execution.consume_gate(
            rid,
            {"action": "reply", "question_id": core.get("runs", rid)["step"], "feedback": "Empty state"},
            gate["gate_job_id"],
        )
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.checkpoint(rid, "advance", "review")
        pending = core.get("runs", rid)
        with pytest.raises(ValueError, match="no longer matches"):
            feature_execution.check_input(pending, "verify", tmp_path, {"sha": "another-candidate"})
        retried = station("verify")
        assert retried["status"] == "pass", retried
        assert retried["checks"][0]["revision"] == checked["checks"][0]["revision"]
        assert station("review")["status"] == "pass"
        assert [r["verify.scenario_tests"]["EMPTY"]["name"] for r in server.reviews] == [
            "pass",
            "pass-repaired",
            "pass-repaired",
        ]
        assert station("result")["candidate_sha"] == checked["checks"][0]["revision"]


def test_resumed_checks_receive_the_builds_named_values(tmp_path, monkeypatch):
    # GIVEN two check stations between the producer and the reviewer.
    lint = """      lint:
        kind: script
        role: check
        inputs: [implement.scenario_tests]
        outputs: {scenario_tests: object, findings: array}
        checks: [checks.lint]
        on: {pass: verify, failed: stop}
"""
    playbook = (
        LINE.replace("on: {pass: verify, failed: stop}", "on: {pass: lint, failed: stop}")
        .replace("inputs: [implement.scenario_tests]", "inputs: [lint.scenario_tests]")
        .replace("      verify:\n", lint + "      verify:\n").replace("rework: 3", "rework: 1")
        .replace("questions: verify", "questions: lint")
    )
    with local_workspace(tmp_path, Reviewer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.builds, server.reviews, server.mode = [], [], "pass"
        project = connect_project(tmp_path / "project", "Resumed outputs", {
            ".gitignore": "junit.xml\n",
            "check.py": CHECK,
            "validate.py": f"import json\nprint(json.dumps([{FINDING!r}]))\n",
            "review.md": "Review repair policy.",
            "check.md": "Check repair policy.",
            "factory-interface.yaml": """version: 1
resources:
  repair.review: {path: review.md}
  repair.check: {path: check.md}
actions:
  checks.lint: {argv: [python3, -c, 'pass']}
  checks.test: {argv: [python3, check.py], report: junit.xml}
  scripts.validate: {argv: [python3, validate.py]}
""",
            "factory.yaml": playbook,
        }, ["case.txt"])
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)

        def attempt(source):
            retry = core.retry_run(source)
            assert core.get("runs", retry["id"])["cursor"] == "lint"
            env.setenv("WM_ROOT_FLOW_JOB_ID", retry["windmill_job_id"])

            def visit(stage):
                env.setenv("WM_JOB_ID", str(uuid.uuid4()))
                result = execution.execute_stage(retry["id"], stage)
                if result["status"] != "questions":
                    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
                    execution.checkpoint(retry["id"], "advance", stage)
                return result

            return retry["id"], visit

        for stage in ("implement", "lint", "verify"):
            assert station(stage)["status"] == "pass"
        assert station("review")["status"] == "revise"
        station("rework")
        server.mode = "pass-repaired"
        for stage in ("implement", "lint", "verify"):
            assert station(stage)["status"] == "pass"
        # The second review asks a question, so stop here as an exhausted order does.
        stopped = {**core.get("runs", run["id"]), "state": "stopped", "error": "Limit for rework reached."}
        core.put("runs", run["id"], stopped)

        # WHEN the resumed attempt is cut off in its first check THEN the next one still resumes.
        cut_off, visit = attempt(run["id"])
        with monkeypatch.context() as broken:
            def unavailable(*args, **kwargs):
                raise RuntimeError("worker unavailable")

            broken.setattr(station_outputs, "check", unavailable)
            with pytest.raises(RuntimeError, match="unavailable"):
                visit("lint")
        core.put("runs", cut_off, {**core.get("runs", cut_off), "state": "stopped", "error": "Station failed."})
        rid, visit = attempt(cut_off)

        # THEN the checks forward the mapping of the build that made this code.
        assert visit("lint")["status"] == "pass"
        assert visit("verify")["outputs"]["scenario_tests"]["EMPTY"]["name"] == "pass-repaired"
        assert visit("review")["status"] == "questions"
        assert server.reviews[-1]["verify.scenario_tests"]["EMPTY"]["name"] == "pass-repaired"
        assert len(server.builds) == 2

        # A question repeats the checks with the same mapping, although this attempt never built.
        gate = execution.prepare_gate(rid, "questions", "review")
        execution.consume_gate(rid, {
            "action": "reply", "question_id": core.get("runs", rid)["step"], "feedback": "Empty state",
        }, gate["gate_job_id"])
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.checkpoint(rid, "advance", "review")
        assert visit("lint")["outputs"]["scenario_tests"]["EMPTY"]["name"] == "pass-repaired"


def test_ambiguous_or_unconnected_input():
    stations = {
        "build": {"kind": "agent", "outputs": {"mapping": "object"}, "next": {"pass": "review"}},
        "review": {"kind": "agent", "inputs": ["build.mapping", "project.policy"], "next": {}},
    }
    station_outputs.resolve(stations, {"project.policy": {}})
    with pytest.raises(ValueError, match="Ambiguous"):
        station_outputs.resolve(stations, {"project.policy": {}, "build.mapping": {}})
    stations["build"]["next"] = {}
    with pytest.raises(ValueError, match="direct incoming"):
        station_outputs.resolve(stations, {"project.policy": {}})


@pytest.mark.parametrize("body", ["print('not JSON')", "print('[{}]')", "raise SystemExit(1)"])
def test_validator_cannot_fail_open(tmp_path, body):
    # GIVEN a passing model WHEN the validator fails THEN no handoff or stale data is available.
    from windmill_factory import worker

    def model(payload):
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "status": "pass",
                                "summary": "Ready",
                                "outputs": {"findings": []},
                                "output_station": "fake",
                            }
                        )
                    }
                }
            ]
        }

    config = {
        "stage": "review",
        "kind": "agent",
        "workdir": str(tmp_path),
        "command_timeout": 10,
        "max_turns": 1,
        "prompt": "review",
        "context": {"inputs": {}},
        "harness": {"actions": {"scripts.validate": {"argv": ["python3", "-c", body]}}},
    }
    station_outputs.configure(
        config,
        {"kind": "agent", "outputs": {"findings": "array"}, "validate_outputs": "scripts.validate"},
        {},
    )
    result = worker.main(config, model)
    assert result["status"] == "failed"
    assert "outputs" not in result and "output_station" not in result
    assert not list(tmp_path.iterdir())


NOTE = "Opened the page at 390 and 1280 px. Both views were readable."


@pytest.mark.parametrize(("answer", "expected"), [
    # Notes beside an explicitly empty output do not reject the candidate.
    ({"findings": [NOTE], "outputs": {"findings": []}}, "pass"),
    # A structured finding contradicts the pass, wherever the reviewer put it.
    ({"findings": [NOTE, FINDING], "outputs": {"findings": []}}, "revise"),
    ({"findings": [{"problem": "Missing verdict"}], "outputs": {"findings": []}}, "revise"),
    ({"findings": [NOTE], "outputs": {"findings": [FINDING]}}, "revise"),
    ({"findings": [], "outputs": {"findings": ["Missing verdict"]}}, "revise"),
    # What the reviewer merely checked is no defect to correct.
    ({"status": "revise", "findings": [NOTE], "outputs": {"findings": [FINDING]}}, "revise"),
    # Without the declared output, nothing says that the notes are harmless.
    ({"findings": [NOTE], "outputs": {}}, "revise"),
    ({"status": "revise", "findings": [NOTE], "outputs": {"findings": []}}, "revise"),
])
def test_review_notes_and_findings(tmp_path, answer, expected):
    config = {
        "stage": "review",
        "outputs": {"findings": "array"},
        "validate_outputs": "scripts.validate",
        "workdir": str(tmp_path),
        "harness": {"actions": {"scripts.validate": {"argv": ["validate"]}}},
    }
    result = {"status": "pass", "summary": "Reviewed.", **answer}
    station_outputs.check(config, result, lambda argv: {"exit_code": 0, "output": "[]"})
    assert result["status"] == expected
    if expected == "pass":
        # THEN the note stays readable and no correction is forwarded
        assert result["summary"] == "Reviewed."
        assert result["findings"] == [NOTE]
        assert result["outputs"]["findings"] == []
    else:
        forwarded = result["outputs"]["findings"]
        assert forwarded
        if FINDING in forwarded:
            assert NOTE not in forwarded


class NotingReviewer(Reviewer):
    def model(self, messages):
        response = super().model(messages)
        if "content" in response and json.loads(messages[1]["content"])["station"] == "review":
            result = {"status": "pass", "summary": "Accepted.", "findings": [NOTE],
                      "outputs": {"decisions": ["ok"], "findings": []}}
            response["content"] = json.dumps(result)
        return response


def test_review_with_notes_delivers(tmp_path):
    # GIVEN a reviewer that passes the candidate and adds a general note
    with local_workspace(tmp_path, NotingReviewer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.builds, server.reviews = [], []
        project = connect_project(
            tmp_path / "project",
            "Review notes",
            {
                ".gitignore": "junit.xml\n",
                "check.py": CHECK,
                "validate.py": "print('[]')\n",
                "review.md": "Review repair policy.",
                "check.md": "Check repair policy.",
                "factory-interface.yaml": """version: 1
resources:
  repair.review: {path: review.md}
  repair.check: {path: check.md}
actions:
  checks.test: {argv: [python3, check.py], report: junit.xml}
  scripts.validate: {argv: [python3, validate.py]}
""",
                "factory.yaml": LINE,
            },
            ["case.txt"],
        )
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)
        server.mode = "pass"
        station("implement")
        assert station("verify")["status"] == "pass"
        # THEN the order reaches delivery without spending a rework round
        assert station("review")["status"] == "pass"
        assert station("result")["status"] == "pass"


class StrictReviewer(Reviewer):
    """Sends the build back twice, then accepts. Keeps every context it saw."""

    def model(self, messages):
        response = super().model(messages)
        context = json.loads(messages[1]["content"])
        self.server.seen.append((context["station"], context, messages[0]["content"]))
        if "content" in response and context["station"] == "review":
            count = sum(station == "review" for station, *_ in self.server.seen)
            finding = {**FINDING, "problem": f"Problem {count}"}
            response["content"] = json.dumps({
                "status": "revise" if count < 3 else "pass", "summary": f"Visit {count}.", "findings": [NOTE],
                "outputs": {"decisions": ["ok"], "findings": [finding] if count < 3 else []},
            })
        return response


def test_builder_knows_the_review_and_the_reviewer_remembers_its_findings(tmp_path):
    line = LINE.replace(
        "        validate_outputs: scripts.validate\n",
        "        validate_outputs: scripts.validate\n        instructions: Check the empty state on a phone.\n",
    ).replace("inputs: [verify.scenario_tests]\n        outputs: {decisions", "inputs: [verify.scenario_tests, repair.review]\n        outputs: {decisions")
    with local_workspace(tmp_path, StrictReviewer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.builds, server.reviews, server.seen = [], [], []
        project = connect_project(
            tmp_path / "project",
            "Converging review",
            {
                ".gitignore": "junit.xml\n",
                "check.py": CHECK,
                "validate.py": "print('[]')\n",
                "review.md": "Review repair policy.",
                "check.md": "Check repair policy.",
                "factory-interface.yaml": """version: 1
resources:
  repair.review: {path: review.md}
  repair.check: {path: check.md}
actions:
  checks.test: {argv: [python3, check.py], report: junit.xml}
  scripts.validate: {argv: [python3, validate.py]}
""",
                "factory.yaml": line,
            },
            ["case.txt"],
        )
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)
        for mode in ("pass", "pass-second", "pass-third"):
            server.mode = mode
            assert station("implement")["status"] == "pass"
            assert station("verify")["status"] == "pass"
            review = station("review")
            if review["status"] == "revise":
                # THEN only the defect goes back, not the reviewer's note
                assert [item["problem"] for item in station("rework")["outputs"]["findings"]] == [review["findings"][0]["problem"]]
        assert review["status"] == "pass"

        def last(name):
            return [(context, prompt) for station, context, prompt in server.seen if station == name]

        # THEN the builder reads what the reviewer will be told
        context, prompt = last("implement")[0]
        assert context["upcoming_reviews"] == {
            "review": {"instructions": "Check the empty state on a phone.", "inputs": {"repair.review": "review.md"}}
        }
        assert "review your own work" in prompt
        # THEN the first review starts without a verdict and later ones know every earlier round
        assert "earlier_reviews" not in last("review")[0][0] and "Do not start a new checklist" not in last("review")[0][1]
        context, prompt = last("review")[-1]
        assert [[f["problem"] for f in entry["findings"]] for entry in context["earlier_reviews"]] == [["Problem 1"], ["Problem 2"]]
        assert "Do not start a new checklist" in prompt
        # THEN planning stations receive neither
        assert not any("upcoming_reviews" in context for context, _ in last("specify"))
