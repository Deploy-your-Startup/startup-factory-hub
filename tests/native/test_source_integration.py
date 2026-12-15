"""Verified source approvals, human ambiguity and a fresh Git verification chain."""

import json
import uuid
from pathlib import Path

import pytest

from test_linked_lines import completed
from test_release_routing import RoutingBoundary
from test_station_routing import routed_project
from test_verification_evidence import local_workspace
from windmill_factory import contracts, core, execution, factory_config, integration_line, line


INTEGRATION = Path(__file__).with_name("compact.yaml").read_text()


class Ambiguous(RoutingBoundary):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        if context["station"] == "analyze":
            assert len(context["source_plans"]) == 2
            if not context["answers"]:
                return {"role": "assistant", "content": json.dumps({
                    "status": "questions", "summary": "Fachliche Entscheidung",
                    "questions": ["Welche Darstellung soll erhalten bleiben?"],
                })}
            assert context["answers"] == ["Beide"]
        return super().model(messages)


def test_pinned_sources_with_question_and_held_delivery(tmp_path):
    with local_workspace(tmp_path, Ambiguous) as (env, server, url):
        project = routed_project(tmp_path, server, url)
        repo = tmp_path / "source"
        with (repo / "factory.yaml").open("a") as stream:
            stream.write(INTEGRATION)
        core.git(repo, "commit", "-qam", "Use the approved inputs")
        # GIVEN two already approved, verified deliveries WHEN their changes conflict
        first = completed(project, env, server, "one")
        assert first["release_decision"]["target"] == "complete" and not server.integration_requests
        second = completed(project, env, server, "two")
        rid = second["release_decision"]["run_id"]
        child = core.get("runs", rid)
        assert server.integration_requests == [rid]
        assert {p["run_id"] for p in child["source_plans"]} == {first["id"], second["id"]}
        with pytest.raises(ValueError):
            integration_line.authorize(child | {"workflow_route": None})
        with pytest.raises(ValueError):
            integration_line.authorize(child | {"base_sha": first["delivery"]["sha"]})
        # THEN only ambiguity pauses the analysis. There is no new approval to manufacture.
        server.mode = "combined"
        env.setenv("WM_ROOT_FLOW_JOB_ID", child["windmill_job_id"])

        def visit(stage, expected="pass"):
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            result = execution.execute_stage(rid, stage)
            assert result["status"] == expected
            if expected == "questions":
                env.setenv("WM_JOB_ID", str(uuid.uuid4()))
                gate = execution.prepare_gate(rid, "questions", stage)
                execution.consume_gate(rid, {
                    "action": "reply", "feedback": "Beide", "question_id": core.get("runs", rid)["step"],
                }, gate["gate_job_id"])
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            execution.checkpoint(rid, "advance", stage)
            return result

        visit("analyze", "questions")
        assert visit("analyze")["conflicts"] == ["case.txt"]
        for stage in ("implement", "verify", "review", "result"):
            visit(stage)
        final = core.get("runs", rid)
        assert final["state"] == "completed" and not final["approved_sha"]
        assert final["release_decision"]["target"] == "stop" and not final["published"]
        assert final["delivery"]["sha"] != first["delivery"]["sha"]
        source = core.get("runs", first["id"])
        core.put("runs", first["id"], source | {"approval_digest": "stale"})
        with pytest.raises(ValueError, match="Quelllauf"):
            integration_line.source_plans(child)


def test_inherit_and_reset_integration():
    hub = factory_config.validate(core.CONFIG_PATH.read_text()+"\nworkflows:\n"+INTEGRATION)
    project = "version: 1\nextends: hub\nworkflows:\n  feature: {}\n"
    configured = contracts.overlay(project, hub)
    assert integration_line.preview(line.resolve_feature(configured, core.FLOW))["start"] == "analyze"
    assert "integration_workflow" not in contracts.overlay(project+"  integration: false\n", hub)


@pytest.mark.parametrize("old,new", [
    ("source_approvals", "automatic"), ("pass: review", "pass: result"), ("pass: implement", "pass: verify"),
    ("failed: stop", "failed: result"), ("feature.verify", "feature.result"), ("questions: analyze", "questions: implement"),
])
def test_cannot_bypass_approved_sources_or_checks(old, new):
    with pytest.raises(ValueError):
        config = factory_config.validate(core.CONFIG_PATH.read_text()+"\nworkflows:\n"+INTEGRATION.replace(old, new))
        line.resolve_feature(config, core.FLOW)
