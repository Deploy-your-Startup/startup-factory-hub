"""Follow named YAML routes through real Git handoff, replay, integration and manual publication."""

import uuid

import pytest

from test_linked_lines import completed, replay_completion
from test_release_routing import RoutingBoundary, project_for_routing
from test_verification_evidence import local_workspace, run_checks
from windmill_factory import core, execution, linked_lines, release_routing


def routed_project(tmp_path, server, url):
    project = project_for_routing(tmp_path, server, url)
    repo = tmp_path / "source"
    with (repo / "factory.yaml").open("a") as stream:
        stream.write("""\
    routing:
      start: files
      stations:
        files:
          uses: changed_files
          paths: ['ca?e.*']
          on: {matched: compare, unmatched: stop, failed: stop}
        compare:
          uses: git_merge
          on: {clean: publish, conflict: combine, failed: stop}
        combine:
          uses: workflow
          workflow: integration
          on: {completed: stop, failed: stop}
""")
    core.git(repo, "commit", "-qam", "Withhold non-matching results and integrated deliveries")
    return project


def finish_integration(run, env, server):
    rid = run["id"]
    server.mode = "combined"
    env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
    for stage in ("specify", "approval", "merge_candidates", "implement", "verify", "review", "result"):
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        if stage == "approval":
            gate = execution.prepare_gate(rid, "station", stage)
            action = {"action": "approve", "digest": gate["digest"]}
            execution.consume_gate(rid, action, gate["gate_job_id"])
        else:
            assert execution.execute_stage(rid, stage)["status"] == "pass"
        env.setenv("WM_JOB_ID", str(uuid.uuid4()))
        execution.checkpoint(rid, "advance", stage)
    return core.get("runs", rid)


def test_pinned_routes_hold_unmatched_and_combined_delivery(tmp_path):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = routed_project(tmp_path, server, url)

        # GIVEN changed_files before git_merge WHEN the verified commit changes another path
        # THEN the path rule ends the run without ever comparing or allowing a manual publish.
        held = completed(project, env, server, "independent")
        decision = held["release_decision"]
        assert (decision["outcome"], decision["target"]) == ("unmatched", "stop")
        assert [step["station"] for step in decision["steps"]] == ["files"]
        with pytest.raises(ValueError, match="Einzelveröffentlichung"):
            core.publish(held["id"])

        # Even another order delivering that exact commit is held before it reaches any workflow.
        alias = core.start_run(project["id"], "Duplicate", project["factory_id"])
        with core.LOCK:
            saved = core.get("runs", alias["id"])
            saved["created"] = held["created"]
            core.put("runs", alias["id"], saved)
        duplicate = run_checks(alias, "independent", server, env)["run"]
        assert duplicate["delivery"]["sha"] == held["delivery"]["sha"]
        assert duplicate["release_decision"]["outcome"] == "failed"
        assert duplicate["release_decision"]["target"] == "stop"

        # WHEN a matching delivery arrives THEN the held commit is not consumed as a partner.
        first = completed(project, env, server, "one")
        clean = first["release_decision"]
        assert (clean["outcome"], clean["target"], clean["partners"]) == ("clean", "complete", [])
        assert clean["steps"][0]["matches"] == ["case.txt"]
        assert [step["target"] for step in clean["steps"]] == ["compare", "complete"]
        with pytest.raises(ValueError, match="sperrt"):
            linked_lines.start(project["factory_id"], [held["id"], first["id"]])

        # WHEN a second matching delivery conflicts THEN a replay reuses one child and a pinned policy.
        second = completed(project, env, server, "two")
        conflict = second["release_decision"]
        assert [(step["station"], step["outcome"]) for step in conflict["steps"]] == [
            ("files", "matched"), ("compare", "conflict"), ("combine", "started")
        ]
        replay_completion(second, env)
        with core.LOCK:
            assert release_routing.decide(core.get("runs", second["id"]))["run_id"] == conflict["run_id"]
        assert server.integration_requests == [conflict["run_id"]]
        with pytest.raises(ValueError, match="Einzelveröffentlichung"):
            core.publish(second["id"])

        # WHEN the integrated result passes review THEN its own rule still keeps publication blocked.
        child = finish_integration(core.get("runs", conflict["run_id"]), env, server)
        assert not child["flow"].get("routing") and child["state"] == "completed"
        assert child["release_decision"]["outcome"] == "completed"
        # Changing the continuation invalidates approval for the original integration.
        modified = {"station": "combine", "next": {"completed": "complete", "failed": "stop"}}
        assert core.plan_digest(child | {"workflow_route": modified}) != child["approval_digest"]
        assert child["release_decision"]["target"] == "stop"
        assert not child["published"]
        with pytest.raises(ValueError, match="Einzelveröffentlichung"):
            core.publish(child["id"])
        retry = core.retry_run(child["id"])
        assert retry["workflow_route"] == child["workflow_route"]
        # WHEN the workflow retry fails THEN its child receipt must describe the failure, not a dispatch.
        env.setenv("WM_ROOT_FLOW_JOB_ID", retry["windmill_job_id"])
        execution.fail_run(retry["id"])
        failed = core.get("runs", retry["id"])["release_decision"]
        assert (failed["outcome"], failed["target"]) == ("failed", "stop")
        assert failed["steps"][0]["station"] == "combine"
