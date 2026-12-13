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
        run.update(
            id=run_id,
            step=job,
            history=[job],
            state="running",
            stage="specify",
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
        print("PASS Windmill interrupted checkout and replay")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
