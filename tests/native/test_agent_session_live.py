"""Real Claude Code and Codex sessions in real containers. Only the model endpoint is scripted."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import pytest

from windmill_factory import agent_session, budgets, core, harness, usage, worker

IMAGE = os.environ.get("FACTORY_SESSION_IMAGE")
ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not IMAGE, reason="Set FACTORY_SESSION_IMAGE to a built worker image")
KINDS = ["claude-code", "codex"]


def docker(*args):
    return subprocess.run(["docker", *args], check=True, capture_output=True, text=True).stdout.strip()


def cache(project):
    return agent_session.hashlib.sha256(project.encode()).hexdigest()[:24]


def sessions(project):
    return docker("ps", "-aq", "--filter", "volume=factory-cache-" + cache(project)).split()


@pytest.fixture(scope="module")
def model():
    name = "factory-model-fixture-" + uuid.uuid4().hex[:8]
    source = str(ROOT / "tests/native/session_model.py")
    docker("create", "--name", name, "--entrypoint=python3", IMAGE, "-I", "/tmp/model.py")
    try:
        docker("cp", source, name + ":/tmp/model.py")
        docker("start", name)
        address = docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name)

        def seen():
            script = "import urllib.request as u;print(u.urlopen('http://127.0.0.1:8080').read().decode())"
            return json.loads(docker("exec", name, "python3", "-c", script))

        for _ in range(50):
            try:
                seen()
                break
            except subprocess.CalledProcessError:
                time.sleep(0.1)
        yield f"http://{address}:8080", seen
    finally:
        docker("rm", "-f", "-v", name)


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    project = uuid.uuid4().hex
    monkeypatch.setattr(core, "get", lambda table, key: {"id": key} if table == "projects" else None)
    queue = tmp_path / "sandbox-queue"
    runner = subprocess.Popen([sys.executable, "-I", str(ROOT / "scripts/sandbox-runner.py"), str(queue), IMAGE,
                               "--workers", "0" * 64])
    for _ in range(100):
        if (queue / "heartbeat").exists():
            break
        time.sleep(0.05)
    work = tmp_path / "jobs/step/repo"
    work.mkdir(parents=True)
    (work / "old.txt").write_text("remove me")
    (work / ".gitignore").write_text("node_modules\n")
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                                  "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(work), *args], check=True)
    yield project, work
    runner.kill()
    runner.wait()
    subprocess.run(["docker", "volume", "rm", "-f", "factory-cache-" + cache(project)], capture_output=True)


def visit(hub, model, kind, mode, *, resume=None, seconds=180, blocked=None):
    project, work = hub
    protocol = "anthropic" if kind == "claude-code" else "responses"
    provider = {"name": "Fixture", "protocol": protocol, "model": "claude-fixture-" + mode, "effort": "medium",
                "base_url": model[0] + "/v1", "api_key": "synthetic-model-key"}
    step = {"id": "step", "stage": "implement"}
    run = {"id": "run", "project_id": project, "provider": provider, "station_providers": {}, "order_id": "order",
           "pricing": usage.CATALOG, "history": ["step"], "stage": "implement", "budgets": {},
           "flow": {"stations": {"implement": {"operation": "build"}}}}
    station = {"kind": "agent", "harness": {"type": kind}, "runner": {"memory_mb": 1536}}
    if blocked:
        run["budgets"] = {"run": {"max_tokens": 1}}
    config = {"workdir": str(work), "prompt": "STATION_RULES " + agent_session.OLD_SHELL, "context": {"task": "Build"},
              "harness": {}, "resume": resume or {}}
    if resume is None:
        config.pop("resume")
    try:
        return agent_session.execute(config, harness.Runtime(config, worker.shell), step=step, run=run,
                                     station=station, seconds=seconds), config
    except budgets.Pause:
        return None, config


def receipts(work):
    return [json.loads(p.read_text()) for p in (work.parent / "usage").glob("*.json")]


@pytest.mark.parametrize("kind", KINDS)
def test_session_builds_keeps_processes_and_sees_its_screenshot(hub, model, kind):
    # GIVEN a checkout WHEN the real CLI edits, keeps a server open and opens its own screenshot
    before = len(model[1]())
    result, _ = visit(hub, model, kind, "work")
    work = hub[1]
    # THEN the model received the image and only repository files return
    assert result == {"status": "pass", "summary": "Image seen."}
    assert (work / "feature.txt").read_text() == "built\n"
    assert not (work / "old.txt").exists() and not (work / "node_modules").exists()
    requests = model[1]()[before:]
    text = json.dumps([r["body"] for r in requests])
    assert "STATION_RULES" in text and "synthetic-model-key" not in text
    # AND the container has the unprivileged user, the history and no Factory data
    output = json.loads((work.parent / "session.json").read_text())["events"]
    seen = "\n".join(e["text"] for e in output if e["role"] == "tool")
    assert "BROWSER built" in seen and "[image]" in seen
    # The model saw this output. Codex omits it from its own events while the server runs.
    assert "/factory-data': No such file" in text and "1000\\n" in text
    assert "synthetic-model-key" not in json.dumps(output)
    receipt, = receipts(work)
    assert receipt["state"] == "done" and receipt["total"] >= 440 and receipt["native_session"]
    assert not sessions(hub[0])


@pytest.mark.parametrize("kind", KINDS)
def test_the_agent_starts_the_compose_stack_and_uses_it_in_the_browser(hub, model, kind):
    # GIVEN no engine WHEN the agent builds and starts the stack of the project
    engines = docker("ps", "-aq", "--filter", "name=factory-engine-")
    volumes = set(docker("volume", "ls", "-q").split())
    before = len(model[1]())
    result, _ = visit(hub, model, kind, "compose", seconds=400)
    text = json.dumps([r["body"] for r in model[1]()[before:]])
    # THEN the published port serves a file of the checkout in the browser of the agent
    events = json.loads((hub[1].parent / "session.json").read_text())["events"]
    assert result == {"status": "pass", "summary": "Image seen."}, "\n".join(e["text"] for e in events[1:])
    assert "BROWSER from-compose" in text
    # AND a container writes into the checkout, while the login stays out of reach
    assert (hub[1] / "site/written.txt").read_text() == "ready\n"
    assert "/engine-root/session: No such file" in text and "/engine-root/workspace\\n" in text
    # AND the engine and its data end with the visit
    assert docker("ps", "-aq", "--filter", "name=factory-engine-") == engines and not sessions(hub[0])
    assert not {v for v in set(docker("volume", "ls", "-q").split()) - volumes if not v.startswith("factory-cache-")}


def test_a_worker_container_reads_events_while_the_session_runs(tmp_path):
    # GIVEN a worker in a container, as in the installed Hub, that shares the queue with the host runner
    sys.path.insert(0, str(ROOT / "scripts"))
    import agent_sessions

    names = ["factory-events-" + uuid.uuid4().hex[:8] for _ in range(2)]
    reader = (
        "import pathlib,time\n"
        "end=time.time()+60\n"
        "while time.time()<end and b'second' not in pathlib.Path('/task/events').read_bytes(): time.sleep(.2)\n"
        "pathlib.Path('/task/seen').touch()\n"
    )
    task = os.open(tmp_path, os.O_DIRECTORY)
    (tmp_path / "lease").touch()
    try:
        with (tmp_path / "events").open("xb") as events:
            docker("run", "-d", "--name", names[0], "-v", f"{tmp_path}:/task", "--entrypoint=python3", IMAGE,
                   "-c", reader)
            docker("create", "--name", names[1], "--entrypoint=sh", IMAGE,
                   "-c", "sleep 3; echo first; sleep 2; echo second; sleep 12")
            # WHEN the session writes events and keeps running
            process = subprocess.Popen(["docker", "start", "--attach", names[1]], stdout=events)
            result = agent_sessions.supervise(task, names[1], process, None)
        ended = time.time()
        # THEN the worker has read them long before the session ends. Closing the file would show them too.
        for _ in range(50):
            if (tmp_path / "seen").exists():
                break
            time.sleep(0.1)
        assert result["exit_code"] == 0
        assert ended - (tmp_path / "seen").stat().st_mtime > 5
    finally:
        os.close(task)
        subprocess.run(["docker", "rm", "-f", "-v", *names], capture_output=True)


@pytest.mark.parametrize("kind", KINDS)
def test_missing_result_object_is_requested_in_the_same_conversation(hub, model, kind):
    result, _ = visit(hub, model, kind, "prose")
    assert result["status"] == "pass"


@pytest.mark.parametrize("kind", KINDS)
def test_budget_pause_continues_the_same_conversation(hub, model, kind, monkeypatch):
    # GIVEN a limit that is reached while a command still runs
    monkeypatch.setattr(budgets, "check", lambda run: None)
    monkeypatch.setattr(budgets, "blocked", lambda run: receipts(hub[1])[0].get("total", 0) >= 100)
    result, config = visit(hub, model, kind, "pause", blocked=True)
    assert result is None and (hub[1] / "feature.txt").exists()
    resume = json.loads(json.dumps(config["resume"]))
    # WHEN the owner extends it THEN a new container continues with the earlier tool results
    result, _ = visit(hub, model, kind, "pause", resume=resume)
    assert result["status"] == "pass" and "Continued after 0" not in result["summary"]
    entries = receipts(hub[1])
    assert len(entries) == 2 and all(e["state"] == "done" for e in entries)
    # Every request reports 110 tokens. The second receipt must not repeat the first conversation.
    assert 200 <= sum(e["total"] for e in entries) <= 330
    assert not sessions(hub[0])


@pytest.mark.parametrize("kind", KINDS)
def test_time_limit_keeps_the_changes(hub, model, kind):
    result, _ = visit(hub, model, kind, "pause", seconds=25)
    assert result["error_kind"] == "timeout" and (hub[1] / "feature.txt").exists()


@pytest.mark.parametrize("kind", KINDS)
def test_rejected_access_is_named_without_provider_text(hub, model, kind):
    with pytest.raises(ValueError) as caught:
        visit(hub, model, kind, "denied", seconds=240)
    assert "sign-in was rejected" in str(caught.value) and "private-detail" not in str(caught.value)
