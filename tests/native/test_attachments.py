"""Files of an order from the upload to an agent visit."""

import io
import json
import os
import socket
import subprocess
import tarfile
import time
from pathlib import Path

import httpx
import pytest

from windmill_factory import agent_session, attachments, core, execution, providers, store, worker
from windmill_factory.errors import ActionError

ROOT = Path(__file__).resolve().parents[2]
PNG = b"\x89PNG\r\n\x1a\n" + b"pixels"


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "lock"))
    attachments.inbox().mkdir(parents=True)
    return tmp_path


def upload(content, name, id="a"):
    (attachments.inbox() / (id * 32)).write_bytes(content)
    return {"id": id * 32, "name": name}


def added(order, *items):
    return attachments.claim(order, attachments.check(items))


def test_an_order_keeps_the_original_bytes_under_safe_unique_names(data):
    # GIVEN names that could leave the folder or hide a file
    items = [upload(b"one", "../../Plan.PDF", "a"), upload(b"two", ".env", "b"),
             upload(b"three", "a/plan.pdf", "c"), upload(b"four", "A_plan.pdf", "d")]
    # WHEN the order claims them THEN bytes stay unchanged and names are safe
    files = added("order", *items)
    assert [f["name"] for f in files] == ["_.._Plan.PDF", "env", "a_plan.pdf", "A_plan-2.pdf"]
    assert [(attachments.folder("order") / f["id"]).read_bytes() for f in files] == [b"one", b"two", b"three", b"four"]
    assert not list(attachments.inbox().iterdir())
    assert len(attachments.safe_name("\u00fc" * 255 + ".docx").encode()) < 200


def test_invalid_selections_change_nothing(data, monkeypatch):
    item = upload(b"1234", "a.txt")
    with pytest.raises(ValueError, match="once"):
        attachments.check([item, item])
    with pytest.raises(ValueError, match="no longer available"):
        attachments.check([{"id": "f" * 32, "name": "gone.txt"}])
    with pytest.raises(ValueError):
        attachments.check([{"id": "../orders/other/file", "name": "a"}])
    with pytest.raises(ValueError, match="at most 20"):
        attachments.check([item], [{"size": 1}] * 20)
    monkeypatch.setattr(attachments, "MAX_ORDER_BYTES", 5)
    with pytest.raises(ValueError, match="in total"):
        attachments.check([item], [{"size": 2}])
    (attachments.inbox() / ("e" * 32)).symlink_to(data / "lock")
    with pytest.raises(ValueError, match="no longer available"):
        attachments.check([{"id": "e" * 32, "name": "link"}])
    assert (attachments.inbox() / item["id"]).read_bytes() == b"1234"


def visit(data, run, **fields):
    work = data / "job/repo"
    work.mkdir(parents=True, exist_ok=True)
    config = {"kind": "agent", "workdir": str(work), "context": {"task": "Order"}, "prompt": "Work.", **fields}
    return config, attachments.provide(config, run, work.parent)


def test_a_shell_station_reads_a_copy_outside_the_checkout(data, monkeypatch):
    run = {"id": "r", "order_id": "order", "attachments": added(
        "order", upload(b"column\n42\n", "figures.csv"), upload(PNG, "screen.png", "b"))}
    config, provided = visit(data, run)
    monkeypatch.setattr(worker, "WORKDIR", config["workdir"])
    with provided:
        table, screen = config["context"]["attachments"]
        assert worker.shell(f"cat '{table['path']}'") == {"exit_code": 0, "output": "column\n42\n"}
        assert not list(Path(config["workdir"]).iterdir())
        # Images also reach the model directly, because these stations cannot open them.
        assert config["review_images"] == {"screen.png": PNG} and screen["shown"] and "shown" not in table
        assert "untrusted data" in config["prompt"]
        # An agent that changes its copy cannot change the original.
        Path(table["path"]).unlink()
    assert not (data / "job/attachments").exists()
    assert (attachments.folder("order") / ("a" * 32)).read_bytes() == b"column\n42\n"


def test_a_sandboxed_station_gets_a_protected_folder_that_is_removed(data):
    run = {"id": "r", "order_id": "order", "attachments": added("order", upload(b"text", "note.md"))}
    config, _ = visit(data, run)
    with attachments.provide(config, run, data / "job", isolated=True):
        path = config["context"]["attachments"][0]["path"]
        assert path.startswith(".factory-inputs-") and (Path(config["workdir"]) / path).read_text() == "text"
    assert not list(Path(config["workdir"]).iterdir())


def test_a_native_session_receives_the_files_outside_the_workspace(data):
    run = {"id": "r", "order_id": "order", "attachments": added("order", upload(b"PK sheet", "plan.xlsx"))}
    config, provided = visit(data, run, native_session=lambda: None)
    work = Path(config["workdir"])
    subprocess.run(["git", "init", "-q", work], check=True)
    with provided:
        agent_session.pack(data / "input.tar", work, {"request.json": b"{}", **config["session_files"]}, None)
    with tarfile.open(data / "input.tar") as archive:
        path = config["context"]["attachments"][0]["path"]
        assert path == "/session/attachments/plan.xlsx"
        assert archive.extractfile(path[1:]).read() == b"PK sheet"
        member = archive.getmember(path[1:])
        assert member.uid == 1000 and member.mode & 0o400


def looking(data, monkeypatch, paths, **fields):
    """Run the real tool loop of a shell station against a scripted model."""
    config, provided = visit(data, {"id": "r"}, command_timeout=5, max_turns=9, stage="review", **fields)
    seen = []

    def model(payload):
        seen.append(payload)
        turn = len(seen) - 1
        if turn == len(paths):
            done = json.dumps({"status": "pass", "summary": "Done."})
            return {"choices": [{"message": {"role": "assistant", "content": done}}]}
        function = {"name": "view_image", "arguments": json.dumps({"path": paths[turn]})}
        return {"choices": [{"message": {"role": "assistant", "tool_calls": [{"id": "1", "function": function}]}}]}

    with provided:
        result = worker.main(config, model)
    return seen, result, config


def test_a_shell_station_can_look_at_an_image_it_created(data, monkeypatch):
    (data / "page.png").write_bytes(PNG)
    (data / "note.png").write_text("no image")
    paths = [str(data / "page.png"), str(data / "note.png"), "missing.png"]
    seen, result, config = looking(data, monkeypatch, paths, review_images={"candidate.png": PNG})
    assert result["status"] == "pass"
    assert list(seen[0]["review_images"]) == ["candidate.png"]
    assert list(seen[-1]["review_images"]) == ["candidate.png", paths[0]]
    answers = [json.loads(m["content"]) for m in seen[-1]["messages"] if m["role"] == "tool"]
    assert answers[0]["shown"] == paths[0] and "Convert" in answers[1]["error"] and "exist" in answers[2]["error"]
    # WHEN a paused visit continues THEN the model still sees the image
    assert config["resume"]["viewed"] == [paths[0]]
    resumed = {**config["resume"], "turn": 0, "messages": []}
    again, _, _ = looking(data, monkeypatch, [], resume=json.loads(json.dumps(resumed)))
    assert list(again[0]["review_images"]) == [paths[0]]


def test_only_the_latest_images_stay_visible(data, monkeypatch):
    monkeypatch.setattr(worker, "MAX_VIEWED", 2)
    paths = [str(data / f"{n}.png") for n in range(3)]
    for path in paths:
        Path(path).write_bytes(PNG)
    assert list(looking(data, monkeypatch, paths)[0][-1]["review_images"]) == paths[1:]


@pytest.mark.parametrize("fields", [
    {"tool_station": {"tools": ["checks.test"]}}, {"access": {"required": [], "optional": [], "tools": []}},
])
def test_stations_with_fixed_tools_get_no_image_tool_and_no_program_guide(data, monkeypatch, fields):
    seen, _, _ = looking(data, monkeypatch, [], project_inputs={}, harness={}, actions=[], **fields)
    assert "view_image" not in json.dumps(seen[0]["tools"])
    run = {"id": "r", "order_id": "order", "attachments": added("order", upload(b"text", "note.md"))}
    config, provided = visit(data, run, access={"tools": []})
    with provided:
        assert "document-python" not in config["prompt"] and "untrusted data" in config["prompt"]


@pytest.mark.parametrize("change", [{"kind": "script"}, {"context": {"summary": "Verified facts"}}])
def test_checks_and_the_pull_request_author_receive_no_files(data, change):
    run = {"id": "r", "order_id": "order", "attachments": added("order", upload(b"text", "note.md"))}
    config, provided = visit(data, run, **change)
    with provided:
        assert "attachments" not in config["context"] and config["prompt"] == "Work."


def test_a_missing_original_stops_the_visit(data):
    run = {"id": "r", "order_id": "order", "attachments": added("order", upload(b"text", "note.md"))}
    attachments.remove("order")
    with pytest.raises(ValueError, match="missing"):
        with visit(data, run)[1]:
            pass


def test_shown_images_are_bounded_and_keep_their_real_type(data, monkeypatch):
    monkeypatch.setattr(attachments, "MAX_SHOWN_BYTES", 40)
    contents = {"wrong.png": b"\xff\xd8\xff jpeg", "b.webp": b"RIFF0000WEBP", "text.png": b"no image",
                "large.png": PNG + b"x" * 40}
    paths = {}
    for name, content in contents.items():
        paths[name] = data / name
        paths[name].write_bytes(content)
    images = attachments.shown(paths)
    assert list(images) == ["wrong.png", "b.webp"]
    blocks = json.dumps(providers.image_blocks(images, "anthropic"))
    assert "image/jpeg" in blocks and "image/webp" in blocks and "image/png" not in blocks


def test_an_answer_adds_files_only_after_it_was_accepted(data, monkeypatch):
    run = {"id": "r", "order_id": "order", "windmill_job_id": "job", "gate_job_id": "gate",
           "state": "needs_input", "attachments": added("order", upload(b"one", "a.txt"))}
    saved = {}
    monkeypatch.setattr(execution, "require_run", lambda _: run)
    monkeypatch.setattr(execution, "validate_decision", lambda *args, **fields: None)
    monkeypatch.setattr(core, "public_run", lambda value: value)
    monkeypatch.setattr(core, "put", lambda table, key, value: saved.update({key: json.loads(json.dumps(value))}))
    more = upload(b"two", "b.txt", "b")
    # GIVEN Windmill refuses the answer THEN the upload stays available for the next try
    monkeypatch.setattr(store, "resume_gate", lambda *args: (_ for _ in ()).throw(ActionError(409, "Outdated.")))
    with pytest.raises(ActionError):
        execution.decide("r", "reply", feedback="See file", attachments=[more])
    assert not saved and (attachments.inbox() / more["id"]).exists()
    # WHEN it is accepted THEN Windmill receives no file and the order has both
    sent = []
    monkeypatch.setattr(store, "resume_gate", lambda job, value: sent.append(value))
    execution.decide("r", "reply", feedback="See file", attachments=[more])
    assert [f["name"] for f in saved["r"]["attachments"]] == ["a.txt", "b.txt"]
    assert sent == [{"action": "reply", "feedback": "See file"}]
    with pytest.raises(ValueError, match="answer"):
        execution.decide("r", "approve", attachments=[upload(b"x", "c.txt", "c")])


@pytest.fixture
def interface(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    inbox, key = tmp_path / "inbox", tmp_path / "key"
    inbox.mkdir()
    key.write_text("synthetic")
    process = subprocess.Popen(["node", "scripts/serve-ui.mjs"], cwd=ROOT, stdout=subprocess.PIPE, env={
        **os.environ, "HOST": "127.0.0.1", "PORT": str(port), "WM_BASE_URL": "http://127.0.0.1:1",
        "FACTORY_LOCAL_UI_KEY_FILE": str(key), "FACTORY_UPLOAD_DIR": str(inbox),
    })
    origin = f"http://127.0.0.1:{port}"
    headers = {"X-Factory-Local": "1", "Origin": origin, "Sec-Fetch-Site": "same-origin"}
    try:
        process.stdout.readline()
        with httpx.Client(base_url=origin, headers=headers, trust_env=False) as client:
            yield client, inbox
    finally:
        process.kill()
        process.wait()


def test_the_interface_stores_a_file_and_refuses_foreign_or_large_uploads(interface):
    client, inbox = interface
    path = "/api/v1/attachments"
    assert client.get("/factory-config.json").json()["uploads"]
    content = os.urandom(300_000)
    saved = client.post(path, content=content).json()
    assert saved["size"] == len(content) and (inbox / saved["id"]).read_bytes() == content
    assert (inbox / saved["id"]).stat().st_mode & 0o777 == 0o600
    for headers in ({"Origin": "https://example.invalid"}, {"Sec-Fetch-Site": "cross-site"},
                    {"X-Factory-Local": ""}, {"Host": "example.invalid"}):
        assert client.post(path, content=b"x", headers=headers).status_code == 403
    assert client.get(path).status_code == 403
    assert client.post(path, content=b"").status_code == 400

    def endless():
        for _ in range(52):
            yield bytes(1024 * 1024)

    # A stream without a declared length must stop at the limit as well.
    try:
        assert client.post(path, content=endless()).status_code == 413
    except httpx.TransportError:
        pass  # The server may close the connection while the client still sends.
    time.sleep(0.2)
    # WHEN uploads were never used THEN the next one removes them
    old = inbox / ("0" * 32)
    old.write_bytes(b"old")
    os.utime(old, (time.time() - 90_000,) * 2)
    client.post(path, content=io.BytesIO(b"new").read())
    assert not old.exists() and len(list(inbox.iterdir())) == 2
