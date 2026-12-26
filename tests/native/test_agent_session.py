"""Session settings, sign-in and returned files without a container."""

import base64
import io
import json
import subprocess
import tarfile
import time
from pathlib import Path

import pytest

from windmill_factory import agent_driver, agent_session, codex_client, core, factory_config, harness, worker

CLAUDE = {"name": "Claude Code", "protocol": "claude"}
CHATGPT = {"name": "ChatGPT", "protocol": "codex", "oauth_id": "a" * 32}


def station(**fields):
    return {"kind": "agent", "harness": {"type": "auto"}, **fields}


def test_the_cli_follows_the_selected_model_access():
    assert agent_session.harness_for(station(), CLAUDE) == "claude-code"
    assert agent_session.harness_for(station(), CHATGPT) == "codex"
    flow = {"stations": {"implement": station(harness={"type": "codex"}), "other": {"kind": "agent"}}}
    agent_session.check(flow, {"implement": CHATGPT, "other": {"protocol": "openai"}})
    with pytest.raises(ValueError, match="needs Codex.*belongs to Claude Code"):
        agent_session.check(flow, {"implement": CLAUDE, "other": CLAUDE})
    with pytest.raises(ValueError, match="no native agent session"):
        agent_session.harness_for(station(), {"name": "OpenRouter", "protocol": "openai"})


@pytest.mark.parametrize("fields,flow,message", [
    ({"tools": ["checks.test"]}, {}, "own tools"),
    ({"tool_policy": {"shell": "ask"}}, {}, "own tools"),
    ({}, {"sandbox": {"enabled": True}}, "sandbox"),
    ({"sandbox": {"enabled": True}}, {}, "sandbox"),
    ({}, {"storage": "records"}, "Git repository"),
    ({"kind": "script"}, {}, "agent stations"),
    ({"role": "result"}, {}, "agent stations"),
    ({"harness": {"type": "gemini"}}, {}, "needs a type"),
    ({"harness": {"type": "codex", "model": "x"}}, {}, "needs a type"),
    ({"runner": {"memory_mb": 100}}, {}, "memory_mb"),
    ({"runner": {"image": "--privileged"}}, {}, "image"),
    ({"runner": {"mounts": ["/"]}}, {}, "supports"),
    ({"harness": None, "runner": {"memory_mb": 2048}}, {}, "needs a harness"),
])
def test_settings_that_would_weaken_or_confuse_a_station_are_rejected(fields, flow, message):
    with pytest.raises(ValueError, match=message):
        agent_session.validate(station(**fields), flow)


def test_factory_yaml_accepts_the_harness_and_names_the_station_on_errors():
    flow = factory_config.parse(core.CONFIG_PATH.read_text())
    flow["stations"]["implement"].update(harness={"type": "auto"}, runner={"memory_mb": 6144})
    assert factory_config.validate_flow(flow)["stations"]["implement"]["harness"] == {"type": "auto"}
    flow["stations"]["implement"]["harness"] = {"type": "other"}
    with pytest.raises(ValueError, match="implement: harness needs a type"):
        factory_config.validate_flow(flow)


def token(expires):
    body = base64.urlsafe_b64encode(json.dumps({"exp": expires}).encode()).decode().rstrip("=")
    return "header." + body + ".signature"


def test_only_a_short_lived_login_leaves_the_hub(tmp_path, monkeypatch):
    # GIVEN stored sign-ins with renewal tokens
    monkeypatch.setattr(core, "DATA", tmp_path)
    (tmp_path / "claude").mkdir()
    record = {"accessToken": "access", "refreshToken": "renewal", "expiresAt": (time.time() + 3600) * 1000}
    credentials = tmp_path / "claude/.credentials.json"
    credentials.write_text(json.dumps({"claudeAiOauth": record}))
    auth = codex_client.home_for("a" * 32) / "auth.json"
    auth.write_text(json.dumps({"tokens": {"access_token": token(time.time() + 3600), "refresh_token": "renewal"}}))
    # WHEN a session starts THEN the container receives no renewal token
    for provider in (CLAUDE, CHATGPT):
        value, seconds = agent_session.login(provider, lambda: pytest.fail("Still valid"))
        assert "renewal" not in json.dumps(value) and 3400 < seconds < 3600
    # WHEN the access token is about to expire THEN the CLI renews it in the Hub first
    credentials.write_text(json.dumps({"claudeAiOauth": record | {"expiresAt": (time.time() + 60) * 1000}}))
    renewed = json.dumps({"claudeAiOauth": record | {"accessToken": "fresh"}})
    assert agent_session.login(CLAUDE, lambda: credentials.write_text(renewed))[0] == {"oauth": "fresh"}
    credentials.write_text(json.dumps({"claudeAiOauth": record | {"expiresAt": 1000}}))
    with pytest.raises(ValueError, match="sign in"):
        agent_session.login(CLAUDE, lambda: None)


def returned(tmp_path, *members):
    inner = io.BytesIO()
    with tarfile.open(fileobj=inner, mode="w") as archive:
        for name, content, link in members:
            entry = tarfile.TarInfo(name)
            if link:
                entry.type, entry.linkname = tarfile.SYMTYPE, link
            entry.size = len(content)
            archive.addfile(entry, io.BytesIO(content))
    empty = io.BytesIO()
    tarfile.open(fileobj=empty, mode="w").close()
    path = tmp_path / "output.tar"
    with tarfile.open(path, "w") as archive:
        for name, data in (("workspace.tar", inner.getvalue()), ("state.tar", empty.getvalue())):
            entry = tarfile.TarInfo("./" + name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return path


@pytest.fixture
def work(tmp_path):
    path = tmp_path / "job/repo"
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", path], check=True)
    (path / ".gitignore").write_text("cache\n")
    (path / "old.txt").write_text("old")
    subprocess.run(["git", "-C", path, "add", "."], check=True)
    return path


def test_returned_files_replace_the_checkout_but_keep_its_git_data(tmp_path, work):
    (work / "cache").write_text("kept")
    head = (work / ".git/HEAD").read_text()
    output = returned(tmp_path, ("new/file.txt", b"new", None), ("link", b"", "new/file.txt"))
    agent_session.unpack(output, work, tmp_path / "state.tar")
    assert (work / "new/file.txt").read_text() == (work / "link").read_text() == "new"
    assert not (work / "old.txt").exists() and (work / "cache").read_text() == "kept"
    assert (work / ".git/HEAD").read_text() == head


def test_a_reviewer_works_on_a_disposable_copy(tmp_path, work):
    agent_session.unpack(returned(tmp_path, ("report.txt", b"x", None)), work, tmp_path / "state.tar", False)
    assert (work / "old.txt").read_text() == "old" and not (work / "report.txt").exists()


def test_only_builders_are_told_to_fix_visual_defects():
    runtime = harness.Runtime({"workdir": "."}, None)
    config = {"prompt": agent_session.OLD_SHELL}
    texts = {op: agent_session.prompt(config, runtime, "codex", op) for op in ("build", "review_candidate", "draft_plan")}
    assert "Fix what looks" in texts["build"] and "Fix what looks" not in texts["review_candidate"]
    assert all("/usr/bin/chromium" in texts[op] and "{" * 2 not in texts[op] for op in ("build", "review_candidate"))
    assert all("docker" in text and "Compose stack" in text for text in texts.values())
    assert "as a finding" in texts["review_candidate"] and "screenshots" not in texts["draft_plan"]


@pytest.mark.parametrize("member", [
    (".git/hooks/pre-commit", b"x", None), ("sub/.GIT/config", b"x", None),
    ("../escape", b"x", None), ("out", b"", "/etc/passwd"), ("out", b"", "../../secret"),
])
def test_returned_files_cannot_leave_the_checkout_or_change_git(tmp_path, work, member):
    with pytest.raises(ValueError, match="Forbidden file change"):
        agent_session.unpack(returned(tmp_path, member), work, tmp_path / "state.tar")
    assert (work / "old.txt").read_text() == "old" and not (tmp_path / "job/escape").exists()


def test_returned_files_do_not_follow_an_ignored_link(tmp_path, work):
    (tmp_path / "outside").mkdir()
    (work / "cache").symlink_to(tmp_path / "outside")
    with pytest.raises(ValueError, match="Forbidden file change"):
        agent_session.unpack(returned(tmp_path, ("cache/file", b"x", None)), work, tmp_path / "state.tar")
    assert not list((tmp_path / "outside").iterdir())


@pytest.mark.parametrize("text", [
    '{"status":"pass","summary":"Done"}',
    'All done.\n\n```json\n{"status":"pass","summary":"Done"}\n```',
    'I used {"status":"revise","summary":"old"} before.\n{"status":"pass","summary":"Done"}',
])
def test_result_is_found_after_a_closing_remark(text):
    assert agent_driver.final_json(text) == {"status": "pass", "summary": "Done"}


@pytest.mark.parametrize("text", ["", None, "Done", '{"summary":"no status"}', '{"status":"great"}'])
def test_text_without_a_result_is_not_accepted(text):
    assert agent_driver.final_json(text) is None


def test_agent_cannot_supply_factory_evidence():
    result = worker.agent_result({"status": "pass", "summary": "ok", "checks": ["forged"], "candidate_sha": "x"})
    assert result == {"status": "pass", "summary": "ok"}


def test_the_session_owns_every_folder_of_the_checkout(tmp_path):
    """Docker creates a folder that the archive does not name as root. The agent could then add no file to it."""
    work = tmp_path / "work"
    (work / "backend" / "collection").mkdir(parents=True)
    (work / "backend" / "collection" / "models.py").write_text("x")
    (work / "README.md").write_text("x")
    subprocess.run(["git", "init", "-q", str(work)], check=True)

    agent_session.pack(tmp_path / "input.tar", work, {}, None)

    with tarfile.open(tmp_path / "input.tar") as archive:
        members = archive.getmembers()
    folders = {member.name: member for member in members if member.isdir()}
    for member in members:
        for parent in list(Path(member.name).parents)[:-1]:
            assert str(parent) in folders, member.name
    assert all(member.uid == member.gid == 1000 for member in members)
    names = [member.name for member in members]
    assert len(names) == len(set(names))
    assert names.index("workspace/backend") < names.index("workspace/backend/collection/models.py")
