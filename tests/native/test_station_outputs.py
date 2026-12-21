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
