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

    run = {"state": "stopped", "error": "Stopped by a human.", "finished": 123}
    monkeypatch.setattr(core, "LOCK", nullcontext())
    monkeypatch.setattr(execution, "require_flow", lambda run_id: run)

    def no_write(*args):
        raise AssertionError("Cancellation must not be overwritten by a late failure handler")

    monkeypatch.setattr(core, "put", no_write)
    execution.fail_run("cancelled", error={"message": "job canceled"})
    assert run == {"state": "stopped", "error": "Stopped by a human.", "finished": 123}


def test_specification_delivery_rejects_redirected_plan_directory(tmp_path):
    import pytest
    from windmill_factory.feature_execution import PLAN_FILES, save_plan_documents

    work = tmp_path / "repo"
    work.mkdir()
    (work / "openspec").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        save_plan_documents(work, "openspec/changes/demo", dict.fromkeys(PLAN_FILES, "Plan"))
    assert not (tmp_path / "changes").exists()


def test_offline_order_boundary_fails_closed(tmp_path, monkeypatch):
    import pytest

    monkeypatch.setenv("FACTORY_KUBERNETES_RUNNERS", "1")
    monkeypatch.setenv("FACTORY_DATA", str(tmp_path))
    monkeypatch.setattr(worker, "WORKDIR", tmp_path)
    with pytest.raises(RuntimeError, match="controller unavailable"):
        worker.shell("touch leaked")
    assert not (tmp_path / "leaked").exists()


def test_order_workspace_transport(tmp_path):
    """Run the actual pod program with its file protocol and a synthetic checkout."""
    import json
    import subprocess
    import sys
    from windmill_factory import order_workspace

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    (repo / ".git/config").write_text("private metadata")
    (repo / "data").write_bytes(b"abc\x00")
    request = dict(
        files=order_workspace.snapshot(repo),
        deadline=time.time() + 15,
        command='test ! -e .git && test -z "$WM_TOKEN" && cp data result && chmod +x result',
    )
    completed = subprocess.run(
        [sys.executable, "-I", "-S", order_workspace.__file__],
        check=True,
        env={"PATH": "/bin:/usr/bin", "WM_TOKEN": "fixture"},
        text=True,
        input=json.dumps(request),
        capture_output=True,
    )
    result = json.loads(completed.stdout)
    assert result["exit_code"] == 0
    out = tmp_path / "out"
    order_workspace.restore(out, result["files"])
    assert (out / "result").read_bytes() == b"abc\x00"
    assert (out / "result").stat().st_mode & 0o111
    assert not (out / ".git").exists()


def test_order_workspace_rejects_links_and_unsafe_results(tmp_path):
    import pytest
    from windmill_factory import order_workspace

    (tmp_path / "link").symlink_to(tmp_path.parent)
    with pytest.raises(ValueError):
        order_workspace.snapshot(tmp_path)
    for path in ("../escape", ".git/config", "/tmp/file", "sub/.GIT/hooks/hook"):
        with pytest.raises(ValueError):
            order_workspace.restore(tmp_path, {path: [False, ""]})


def test_order_workspace_omits_git_file_in_real_verification_worktree(tmp_path):
    import subprocess
    from windmill_factory import order_workspace

    repo = tmp_path / "source"
    candidate = tmp_path / "candidate"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / "check.py").write_text("assert True")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", "commit", "-qm", "Check"],
        cwd=repo,
        check=True,
    )
    subprocess.run(["git", "worktree", "add", "--detach", str(candidate), "HEAD"], cwd=repo, check=True)
    assert (candidate / ".git").is_file()
    assert order_workspace.snapshot(candidate) == order_workspace.snapshot(repo)
