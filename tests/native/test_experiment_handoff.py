"""Owner-confirmed experiment handoffs using native actions, a measured record and real Git."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from test_linked_lines import LinkedBoundaries, project_with_provider
from test_verification_evidence import local_workspace, run_checks
from windmill_factory import core, entry, execution, product_experiment

PLAN = {
    "hypothesis": "Improve empty search results", "audience": "Search users",
    "distribution": "Show hint", "event": "Refine query", "source": "Counters",
    "start": "2026-01-01", "end": "2026-01-03", "minimum": 10, "target": 3,
}


def enable(tmp_path, project):
    repo = tmp_path / "source"
    with (repo / "factory.yaml").open("a") as stream:
        stream.write("  experiment:\n    on: {approved: {workflow: feature}}\n")
    core.git(repo, "commit", "-qam", "Connect successful experiments to feature planning")
    stored = core.get("projects", project["id"])
    core.git(core.mirror(project), "fetch", "origin", "HEAD")
    stored["sha"] = core.git(core.mirror(project), "rev-parse", "FETCH_HEAD")
    core.put("projects", stored["id"], stored)


def complete(factory_id, env, *, count=4, decision="approve"):
    run = entry.call("start_experiment", {"factory_id": factory_id, "value": PLAN})["data"]
    rid = run["id"]
    env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])

    def job():
        env.setenv("WM_JOB_ID", str(uuid4()))

    def choose(stage, action, feedback=""):
        job()
        gate = execution.prepare_gate(rid, "station", stage)
        job()
        execution.consume_gate(
            rid, {"action": action, "digest": gate["digest"], "feedback": feedback}, gate["gate_job_id"],
        )
        job()
        execution.advance(rid, stage)
        return gate["digest"]

    observation = product_experiment.Observation(
        eventCount=count, sampleSize=10, source="Local counts", recordedAt="2026-01-04",
    )
    choose("record", "approve", observation.model_dump_json())
    job()
    assert execution.execute_stage(rid, "measure")["status"] == "pass"
    job()
    assert execution.advance(rid, "measure")["target"] == "choose"
    return {"experiment_id": rid, "experiment_digest": choose("choose", decision)}


def submit(value):
    return entry.call("new_run", {"value": value})


def test_handoff_requires_separate_owner_action_and_preserves_feature_approval(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN a supported experiment with an explicit feature connection and owner approval
        project = project_with_provider(tmp_path, server, url)
        enable(tmp_path, project)
        order = complete(project["factory_id"], env)
        rid = order["experiment_id"]
        detail = entry.call("run", {"run_id": rid})["data"]
        assert detail["experiment"]["feature_digest"] == order["experiment_digest"]
        assert len(core.all_items("runs")) == 1
        assert submit(order | {"experiment_digest": "0" * 64})["error"]["status"] == 409

        # WHEN the owner requests the feature twice concurrently
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(submit, [order, order])

        # THEN one linked order starts with its own unapproved plan and current verification checks.
        child = first["data"]
        assert child["id"] == second["data"]["id"] == core.get("runs", rid)["feature_run_id"]
        assert child["experiment_source"] == {"run_id": rid, "digest": order["experiment_digest"]}
        assert child["task"] == PLAN["hypothesis"]
        assert child["stage"] == "specify" and not child["approved_sha"]
        detail = run_checks(child, "success", server, env)
        assert detail["run"]["state"] == "completed"
        assert {"approval", "verify", "review"} <= {step["stage"] for step in detail["steps"]}
        assert core.retry_run(child["id"])["experiment_source"] == child["experiment_source"]
        assert submit(order)["data"]["id"] == child["id"]


@pytest.mark.parametrize(("count", "decision"), [(1, "approve"), (4, "reject")])
def test_unmet_target_or_rejection_cannot_start_a_feature(tmp_path, count, decision):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN a missed goal or a declined experiment WHEN posting even its genuine decision digest
        project = project_with_provider(tmp_path, server, url)
        enable(tmp_path, project)
        order = complete(project["factory_id"], env, count=count, decision=decision)
        # THEN neither a UI action nor a model job is available.
        assert not entry.call("run", {"run_id": order["experiment_id"]})["data"]["experiment"]["feature_digest"]
        assert submit(order)["error"]["status"] == 409
        assert len(core.all_items("runs")) == 1


def test_later_opt_in_cannot_upgrade_old_runs_or_override_new_opt_out(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN a successful experiment started before a rule was configured
        project = project_with_provider(tmp_path, server, url)
        old = complete(project["factory_id"], env)
        enable(tmp_path, project)
        # WHEN the rule is enabled THEN it cannot grant an old experiment a new destination.
        assert submit(old)["error"]["status"] == 409
        new = complete(project["factory_id"], env)
        # A fresh project-level opt-out must also be honored when a child is requested.
        repo = tmp_path / "source"
        path = repo / "factory.yaml"
        path.write_text(path.read_text().split("  experiment:")[0] + "  experiment: false\n")
        core.git(repo, "commit", "-qam", "Disable handoff")
        assert "deaktiviert" in submit(new)["error"]["detail"]
        assert len(core.all_items("runs")) == 2


def test_changed_measurement_cannot_reuse_owner_digest(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN an accepted measurement whose evidence no longer matches the approved record
        project = project_with_provider(tmp_path, server, url)
        enable(tmp_path, project)
        order = complete(project["factory_id"], env)
        run = core.get("runs", order["experiment_id"])
        step = core.get("steps", run["history"][-2])
        step["result"]["checks"][0]["output"] += " "
        core.put("steps", step["id"], step)

        # WHEN the unchanged decision is sent THEN no follow-up is started.
        assert submit(order)["error"]["status"] == 409
        assert len(core.all_items("runs")) == 1
