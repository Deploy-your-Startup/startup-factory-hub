"""An order starts on the newest source commit, also when the Hub only holds shallow history."""

import json
import uuid

import pytest

from tests.native.test_verification_evidence import local_workspace, project_at
from windmill_factory import core, execution


@pytest.mark.parametrize("shallow", [False, True])
def test_run_starts_after_the_source_advances(tmp_path, shallow):
    # Git copies only referenced commits out of a shallow mirror.
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", dict(name="Demo model", model="fixture", base_url=url + "/v1"))
        source = tmp_path / "repo"
        project = project_at(source)
        core.git(source, "commit", "--allow-empty", "-qm", "Second")
        if shallow:
            mirror = core.mirror(project)
            mirror.rename(tmp_path / "full.git")
            core.command(["git", "clone", "-q", "--bare", "--depth", "1", "file://" + str(source), str(mirror)])
            assert core.git(mirror, "rev-parse", "--is-shallow-repository") == "true"
        (source / "case.txt").write_text("advanced\n")
        core.git(source, "add", "case.txt")
        core.git(source, "commit", "-qm", "Advanced")
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        assert run["sha"] == core.git(source, "rev-parse", "HEAD")
        env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        step = str(uuid.uuid4())
        env.setenv("WM_JOB_ID", step)
        env.setattr(core, "model_request", lambda *args, **kwargs: {"choices": [{"message": {
            "role": "assistant", "content": json.dumps({"status": "pass", "summary": "Ready"}),
        }}]})
        execution.execute_stage(run["id"], "specify")
        assert (core.DATA / "jobs" / step / "repo/case.txt").read_text() == "advanced\n"
