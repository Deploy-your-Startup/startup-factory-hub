"""Real shell boundary: credentials, executable tool home, timeouts and environment failures."""

import time

from windmill_factory import worker


def test_project_command_does_not_inherit_windmill_token(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "WORKDIR", str(tmp_path))
    monkeypatch.setenv("WM_TOKEN", "private-job-token")
    monkeypatch.setenv("FACTORY_GIT_TOKEN", "private-git-token")
    result = worker.shell('test -z "$WM_TOKEN" && test -z "$FACTORY_GIT_TOKEN" && printf clean')
    assert result == {"exit_code": 0, "output": "clean"}


def test_shell_preserves_status_and_text_around_non_utf8_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "WORKDIR", str(tmp_path))
    (tmp_path / "output").write_bytes("Grüße ".encode() + b"\x8b Ende")
    result = worker.shell("cat output >&2; exit 7")
    assert result == {"exit_code": 7, "output": "Grüße � Ende"}


def test_command_timeout_terminates_background_descendants(tmp_path, monkeypatch):
    monkeypatch.setattr(worker, "WORKDIR", str(tmp_path))
    result = worker.shell("(sleep 1; touch late-output) & wait", timeout=0.1)
    assert result["exit_code"] == 124
    time.sleep(1.1)
    assert not (tmp_path / "late-output").exists()
    assert not worker.CHILDREN


def test_executable_tools_can_run_from_persistent_home(tmp_path, monkeypatch):
    tool = tmp_path / "node-probe"
    tool.write_text("#!/bin/sh\nprintf executable")
    tool.chmod(0o755)
    monkeypatch.setattr(worker, "WORKDIR", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    result = worker.shell('"$HOME/node-probe"')
    assert result == {"exit_code": 0, "output": "executable"}


def test_missing_command_is_environment_failure_not_code_finding(tmp_path):
    result = worker.main(
        {
            "workdir": str(tmp_path),
            "command_timeout": 5,
            "stage": "verify",
            "harness": {
                "actions": {"checks.test": {"argv": ["factory_command_that_does_not_exist"]}},
                "selected": ["checks.test"],
            },
        },
        None,
    )
    assert result["status"] == "failed"
    assert result["error_kind"] == "environment"


def test_failure_handler_preserves_explicit_human_cancellation(monkeypatch):
    from contextlib import nullcontext
    from windmill_factory import core, execution

    run = {"state": "stopped", "error": "Vom Menschen gestoppt.", "finished": 123}
    monkeypatch.setattr(core, "LOCK", nullcontext())
    monkeypatch.setattr(execution, "require_flow", lambda run_id: run)

    def no_write(*args):
        raise AssertionError("Cancellation must not be overwritten by a late failure handler")

    monkeypatch.setattr(core, "put", no_write)
    execution.fail_run("cancelled", error={"message": "job canceled"})
    assert run == {"state": "stopped", "error": "Vom Menschen gestoppt.", "finished": 123}


def test_specification_delivery_rejects_redirected_plan_directory(tmp_path):
    import pytest
    from windmill_factory.feature_execution import PLAN_FILES, save_plan_documents

    work = tmp_path / "repo"
    work.mkdir()
    (work / "openspec").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        save_plan_documents(work, "openspec/changes/demo", dict.fromkeys(PLAN_FILES, "Plan"))
    assert not (tmp_path / "changes").exists()
