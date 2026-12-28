"""Failed checks keep their output for the owner. A full disk stops an order and never counts as a defect."""

import json
import uuid
from collections import namedtuple

import pytest

from test_verification_evidence import approve_order, check_visit, local_workspace, project_at
from windmill_factory import actions, core, disk, execution

Usage = namedtuple("Usage", "total used free")
OUTPUT = "DEMO-UNFILTERED-COMMAND-OUTPUT"


class Space:
    """The two disks a worker sees: Docker's own and the Factory data."""

    def __init__(self, env):
        self.docker = self.data = 100
        env.setattr(disk.shutil, "disk_usage", self.usage)
        env.setenv("FACTORY_MIN_FREE_GB", "5")

    def usage(self, path):
        return Usage(0, 0, int((self.docker if str(path) == "/" else self.data) * disk.GB))


@pytest.fixture
def order(tmp_path):
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo", "model": "fixture"})
        project = project_at(tmp_path / "repo", rework=True)
        space = Space(env)
        env.setattr(actions, "native_log", lambda step: "WINDMILL-LOG")
        run = core.start_run(project["id"], "Maintain search", project["factory_id"])
        server.mode = "pass-first"
        yield run, env, server, space


def fails(run, station, stage):
    """The native failure handler of the flow stops the order after the job raised."""
    with pytest.raises(disk.Full):
        station(stage)
    execution.fail_run(run["id"])
    stopped = core.get("runs", run["id"])
    assert (stopped["state"], stopped["failure"]["code"]) == ("stopped", "disk")
    assert stopped["rework"] == 0
    assert "Free space" in stopped["failure"]["next"]
    return stopped


def test_failed_check_keeps_its_output_for_the_owner_only(order):
    run, env, server, _ = order
    server.mode = "failed"
    station = approve_order(run, env)
    assert station("implement")["status"] == "pass"
    assert station("verify")["status"] == "failed"
    visit = check_visit(actions.run(run["id"]))

    log = actions.step_log(visit["id"])
    assert log.startswith("== checks.test failed ==\n") and OUTPUT in log and log.endswith("WINDMILL-LOG")
    saved = core.DATA / "jobs" / visit["id"] / "failed-output.log"
    assert saved.stat().st_mode & 0o777 == 0o600

    # Neither the evidence, the run commit nor another agent receives it.
    assert OUTPUT not in json.dumps(actions.run(run["id"]))
    repo = core.mirror(core.get("projects", run["project_id"]))
    assert OUTPUT not in core.git(repo, "show", f"refs/heads/runs/{run['id']}")
    assert core.get("runs", run["id"])["cursor"] == "rework"


def test_passing_check_saves_nothing(order):
    run, env, _, _ = order
    station = approve_order(run, env)
    station("implement")
    assert station("verify")["status"] == "pass"
    assert actions.step_log(check_visit(actions.run(run["id"]))["id"]) == "WINDMILL-LOG"


def test_known_credentials_are_hidden(tmp_path):
    from windmill_factory import diagnostics

    diagnostics.keep_output(tmp_path, "checks.test", "token=synthetic-secret", ["synthetic-secret"])
    assert "synthetic-secret" not in diagnostics.failed_output(tmp_path)


@pytest.mark.parametrize("name", ["docker", "data"])
def test_low_space_stops_before_the_check_and_retry_repeats_only_the_check(order, name):
    run, env, _, space = order
    station = approve_order(run, env)
    assert station("implement")["status"] == "pass"
    built = core.get("runs", run["id"])["sha"]

    # GIVEN too little space WHEN the checks are due THEN no command runs and no rework starts.
    setattr(space, name, 4.9)
    stopped = fails(run, station, "verify")
    visit = core.get("steps", stopped["history"][-1])
    assert "checks" not in visit["result"] and not (core.DATA / "jobs" / visit["id"] / "repo").exists()

    # WHEN the owner freed space THEN Try again keeps the plan and the build.
    setattr(space, name, 50)
    retry = core.retry_run(run["id"])
    assert retry["resume_verify"] and retry["sha"] == built
    assert "prior_verification" not in retry
    env.setenv("WM_ROOT_FLOW_JOB_ID", retry["windmill_job_id"])
    env.setenv("WM_JOB_ID", str(uuid.uuid4()))
    assert execution.execute_stage(retry["id"], "verify")["status"] == "pass"


@pytest.mark.parametrize("evidence", ["message", "exhausted"])
def test_check_that_fills_the_disk_is_not_a_defect(order, evidence):
    run, env, server, space = order
    station = approve_order(run, env)
    server.mode = "exit"
    assert station("implement")["status"] == "pass"
    shell = execution.worker.shell

    def fill(command, timeout=None):
        result = shell(command, timeout)
        if command == ["python3", "check.py"]:
            if evidence == "message":
                result["output"] += "write /var/lib/docker/tmp: no space left on device"
            else:
                space.docker = 0.2
        return result

    env.setattr(execution.worker, "shell", fill)
    stopped = fails(run, station, "verify")
    assert OUTPUT in actions.step_log(stopped["history"][-1])


def test_check_that_only_uses_much_space_remains_a_finding(order):
    run, env, server, space = order
    station = approve_order(run, env)
    server.mode = "exit"
    station("implement")
    shell = execution.worker.shell

    def use(command, timeout=None):
        if command == ["python3", "check.py"]:
            space.docker = 3
        return shell(command, timeout)

    env.setattr(execution.worker, "shell", use)
    assert station("verify")["status"] == "failed"
    assert core.get("runs", run["id"])["cursor"] == "rework"


@pytest.mark.parametrize("setting", ["", "0"])
def test_without_a_limit_nothing_stops(monkeypatch, tmp_path, setting):
    space = Space(monkeypatch)
    space.docker = 0.1
    monkeypatch.setenv("FACTORY_MIN_FREE_GB", setting)
    disk.require()


def test_kubernetes_commands_ignore_the_disk_of_the_worker(monkeypatch):
    Space(monkeypatch).docker = 0.1
    monkeypatch.setenv("FACTORY_KUBERNETES_RUNNERS", "1")
    disk.require()
    assert not disk.exhausted("assertion failed") and disk.exhausted("ENOSPC: write")
