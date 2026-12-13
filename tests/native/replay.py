"""Reproduce a worker restart against a disposable Windmill workspace and Git mirror."""

import os
import uuid

from smoke import call, connected_factory, store, until
from windmill_factory import core, execution


def main():
    server, _, project, _, _ = connected_factory("Interrupted checkout")
    try:
        # GIVEN a real flow's snapshot and a worker lost after cloning, before saving a result
        source = call("new_run", value={"project_id": project["id"], "task": "Add a greeting"})
        run = until(source["id"], {"awaiting_approval", "stopped"})
        assert run["state"] == "awaiting_approval"
        call("decision", run_id=source["id"], value={"action": "stop"})
        job = str(uuid.uuid4())
        run_id = uuid.uuid4().hex[:12]
        other = run["sha"]
        run.update(
            id=run_id,
            step=job,
            stage_job_id=job,
            history=[job],
            state="running",
            stage="specify",
            cursor="specify",
            transitions=[],
            sha=run["base_sha"],
            revision=0,
            messages=[],
            previous={},
            windmill_job_id=str(uuid.uuid4()),
        )
        store.put("runs", run_id, run)
        store.put(
            "steps",
            job,
            dict(
                id=job,
                run_id=run_id,
                stage="specify",
                state="running",
                input_sha=run["sha"],
                result=None,
                started=1,
                created=1,
            ),
        )
        work = core.DATA / "jobs" / job / "repo"
        work.parent.mkdir(parents=True)
        core.command(["git", "clone", "--no-hardlinks", str(core.mirror(project)), str(work)])
        (work / "interrupted.txt").write_text("unfinished")
        os.environ.update(WM_JOB_ID=job, WM_ROOT_FLOW_JOB_ID=run["windmill_job_id"])

        # A duplicate of a paused native job cannot authorize a budget continuation.
        store.put("runs", run_id, {**run, "budget_step": job, "state": "budget_paused"})
        assert execution.execute_stage(run_id, "specify")["status"] == "budget_pause"
        assert store.get("runs", run_id)["state"] == "budget_paused"

        # WHEN the input has advanced THEN reject the stale worker before moving its checkout.
        store.put("runs", run_id, {**run, "sha": "0" * 40})
        try:
            execution.execute_stage(run_id, "specify")
        except ValueError as error:
            assert "veraltet" in str(error)
        else:
            raise AssertionError("stale worker accepted")
        assert (work / "interrupted.txt").is_file()
        store.put("runs", run_id, run)

        # WHEN Windmill redelivers the job, including a duplicate after completion
        result = execution.execute_stage(run_id, "specify")
        assert result["status"] == "pass"
        sha = core.git(work, "rev-parse", "HEAD")
        assert execution.execute_stage(run_id, "specify")["status"] == "pass"

        # THEN only one clean commit based on the pinned input is recorded
        assert core.git(work, "rev-parse", "HEAD^") == run["base_sha"]
        assert store.get("runs", run_id)["history"] == [job]
        assert store.get("steps", job)["output_sha"] == sha
        assert not (work / "interrupted.txt").exists()
        assert next(work.parent.glob("interrupted-*/repo/interrupted.txt")).read_text() == "unfinished"
        completed = store.get("steps", job)
        assert completed["redeliveries"] == 1

        # GIVEN the push succeeded but either Windmill resource write was lost
        pending = {
            **completed,
            "state": "running",
            "pending": {"sha": sha, "result": completed["result"]},
            "result": None,
        }
        pending.pop("output_sha")
        # WHEN the checkout is gone, recovery must only need the mirror and pinned intent.
        work.rename(work.parent / "lost")
        for interrupted in (pending, completed):
            store.put("runs", run_id, run)
            store.put("steps", job, interrupted)
            assert execution.execute_stage(run_id, "specify") == result
            assert execution.execute_stage(run_id, "specify") == result
            recovered = store.get("runs", run_id)
            assert recovered["sha"] == sha and recovered["revision"] == 1
            assert recovered["history"] == [job] and len(recovered["messages"]) == 1
            assert not work.exists()

        # GIVEN a separate budget continuation job WHEN it is redelivered
        # THEN the same logical visit is recovered, with no second model call.
        continuation = str(uuid.uuid4())
        os.environ["WM_JOB_ID"] = continuation
        store.put("runs", run_id, {**run, "stage_job_id": continuation})
        store.put("steps", job, pending)
        assert execution.execute_stage(run_id, "specify") == result
        assert store.get("runs", run_id)["history"] == [job]
        os.environ["WM_JOB_ID"] = job

        # THEN an unrelated head must never be adopted, overwritten or rerun.
        store.put("runs", run_id, run)
        store.put("steps", job, pending)
        mirror = core.mirror(project)
        ref = "refs/heads/runs/" + run_id
        assert other != sha
        core.git(mirror, "update-ref", ref, other, sha)
        try:
            execution.execute_stage(run_id, "specify")
        except ValueError as error:
            assert "Git" in str(error)
        else:
            raise AssertionError("divergent mirror accepted")
        assert core.git(mirror, "rev-parse", ref) == other
        assert store.get("runs", run_id)["sha"] == run["sha"]
        execution.fail_run(run_id, {"message": "token=NEVER_SHOW"})
        detail = call("run", run_id=run_id)
        assert "NEVER_SHOW" not in str(detail) and "pending" not in detail["steps"][0]
        assert "Git" in detail["run"]["error"]
        assert detail["run"]["failure"]["redeliveries"] >= 1
        # GIVEN native failure payloads WHEN the handler runs twice THEN only
        # the first safe diagnosis reaches both the run and its failed visit.
        for message, code in (("lost heartbeat", "worker"), ("timed out", "timeout"), ("unknown", "flow")):
            store.put("runs", run_id, run)
            store.put("steps", job, {**completed, "state": "running", "result": None})
            execution.fail_run(run_id, {"message": message + " https://user:NEVER_SHOW@host"})
            execution.fail_run(run_id, {"message": "canceled"})
            detail = call("run", run_id=run_id)
            assert "NEVER_SHOW" not in str(detail)
            assert detail["run"]["failure"]["code"] == code
            assert detail["steps"][0]["result"]["summary"] == detail["run"]["error"]
        print("PASS Windmill interrupted checkout and replay")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
