"""An approved scenario without a passing test cannot reach the review, whatever the agent reports."""

import json

import pytest

from test_verification_evidence import CHECK, Boundaries, approve_order, connect_project, local_workspace
from windmill_factory import core, requirement_evaluation, scenario_tests

NESTED = "search/results/empty"
PLANS = {
    "heading": ("### Scenario: SEARCH-EMPTY — Notice", "SEARCH-EMPTY"),
    "comment": (f"#### Scenario: Notice\n\n<!-- id: {NESTED} -->\n- **THEN** it appears", NESTED),
    "uncovered": ("### Scenario: SEARCH-EMPTY — Notice\n\n### Scenario: SEARCH-MANY — List", "SEARCH-EMPTY"),
    "unnamed": ("### Scenario: Notice", "SEARCH-EMPTY"),
}


class Planner(Boundaries):
    def model(self, messages):
        message = super().model(messages)
        if json.loads(messages[1]["content"])["station"] == "specify" and message.get("content"):
            result = json.loads(message["content"])
            if "documents" in result:
                result["documents"]["specs/feature/spec.md"] = "# Search\n\n" + self.server.plan
            message["content"] = json.dumps(result)
        return message


@pytest.mark.parametrize("case", PLANS)
def test_scenarios_are_compared_with_the_report(tmp_path, case):
    plan, covered = PLANS[case]
    with local_workspace(tmp_path, Planner) as (env, server, url):
        server.mode, server.plan = "pass", plan
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "repo", "Search", {
            ".gitignore": "junit.xml\n", "check.py": CHECK.replace("SEARCH-EMPTY", covered),
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": "version: 1\nextends: hub\nworkflows:\n  feature:\n    line: {plan_review: false}\n"
                            "    stations:\n      verify: {require_scenarios: true}\n      specify: {outputs: {"
                            "proposal: {type: file, path: proposal.md}, tasks: {type: file, path: tasks.md}, "
                            "scenarios: {type: file, path: specs/feature/spec.md}}}\n"
                            + "".join(f"      {name}: {{inputs: [specify.proposal, specify.tasks, specify.scenarios]}}\n"
                                      for name in ("approval", "implement")) + "    publish: {mode: local}\n",
        }, ["case.txt"])
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        # GIVEN an approved plan and an agent that reports success WHEN the checks pass
        station = approve_order(run, env)
        station("implement")
        proof = station("verify")
        run = core.get("runs", run["id"])
        # THEN only a named, executed test counts
        if case in ("heading", "comment"):
            assert proof["status"] == "pass" and run["cursor"] == "review"
        elif case == "uncovered":
            assert proof["status"] == "failed" and run["cursor"] == "rework" and "delivery" not in proof
            (finding,) = proof["findings"]
            assert "SEARCH-MANY" in finding["problem"]
            assert station("rework")["findings"] == [finding]
        else:
            assert run["state"] == "stopped" and "no scenario IDs" in run["error"]


def test_identifiers():
    assert requirement_evaluation.valid_id("a/b/c-1") and not requirement_evaluation.valid_id("a//b")
    assert not requirement_evaluation.valid_id("a" * 161) and not requirement_evaluation.valid_id("/a")
    with pytest.raises(ValueError):
        scenario_tests.validate({"files": ["a.ts"], "scenario": "/{id}/", "assertion": "expect("})
