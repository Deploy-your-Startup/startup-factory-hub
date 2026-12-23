import pytest

from windmill_factory import attachments, channels, core, execution, factories, store
from windmill_factory.errors import ActionError


def test_line_controls_available_outcomes(monkeypatch):
    monkeypatch.setattr(channels.core, "human_request", lambda run: {"kind": "decision"})
    station = {"label": "Dispatch", "outcomes": ["approve", "reject"]}
    run = dict(id="order", stage="choice", state="awaiting_approval", gate_job_id="first",
               flow={"stations": {"choice": station}})
    first, actions = channels.present(run)
    assert [a["label"] for a in first["actions"]] == ["Approve", "Reject"]
    assert channels.present(run, "first")[0]["actions"] == []
    station["outcomes"] = ["reject"]
    run["gate_job_id"] = "next"
    second, updated = channels.present(run)
    assert [a["label"] for a in second["actions"]] == ["Reject"]
    assert not actions.keys() & updated.keys()


@pytest.fixture
def line(tmp_path, monkeypatch):
    """One bound line. Its order waits for text after the opening message."""
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(core, "LOCK", store.FileLock(tmp_path / "lock"))
    attachments.inbox().mkdir(parents=True)
    tables = {}
    monkeypatch.setattr(core, "get", lambda table, key: tables.get((table, key)))
    monkeypatch.setattr(core, "put", lambda table, key, value: tables.update({(table, key): value}))
    monkeypatch.setattr(factories, "require", lambda key: {"project_id": "project"})
    flow = {"stations": {"plan": {"label": "Plan", "outcomes": ["revise", "reject"]}}}

    def start(project, task, factory, *, conversation, attachments):
        files = channels.order_files.claim("order", channels.order_files.check(attachments))
        tables["runs", "r"] = dict(id="r", order_id="order", factory_id=factory, stage="plan", flow=flow,
                                   state="awaiting_approval", gate_job_id="gate", windmill_job_id="job",
                                   attachments=files)
        tables["conversations", conversation] = {"run": "r"}

    monkeypatch.setattr(core, "start_run", start)
    monkeypatch.setattr(core, "human_request", lambda run: {"kind": "decision"})
    monkeypatch.setattr(core, "public_run", lambda run: run)
    monkeypatch.setattr(core, "decide", execution.decide)
    monkeypatch.setattr(execution, "validate_decision", lambda *args, **fields: None)
    monkeypatch.setattr(store, "resume_gate", lambda *args: None)

    def send(**fields):
        return channels.exchange(channels.Conversation(
            factory="a" * 12, channel="C", actor="U", thread="1", **fields))

    return send, tables


def upload(name, content, letter):
    (attachments.inbox() / (letter * 32)).write_bytes(content)
    return {"id": letter * 32, "name": name}


def test_files_of_the_opening_message_and_a_reply_belong_to_the_order(line):
    send, tables = line
    opening = dict(start=True, event="open", text="See image", attachments=[upload("one.png", b"1", "a")])
    view = send(**opening)
    revise, reject = (action["id"] for action in view["actions"])
    # A repeated delivery keeps the order although its upload was already used.
    assert send(**opening) == view
    # A button takes no files and the refused message changes nothing.
    more = [upload("two.png", b"2", "b")]
    with pytest.raises(ActionError) as error:
        send(action=reject, event="x", attachments=more)
    assert error.value.status_code == 409
    reply = dict(action=revise, event="reply", text="And this", attachments=more)
    send(**reply)
    send(**reply)
    files = tables["runs", "r"]["attachments"]
    assert [(f["name"], (attachments.folder("order") / f["id"]).read_bytes()) for f in files] == [
        ("one.png", b"1"), ("two.png", b"2")]


def test_a_missing_file_is_named_and_nothing_is_submitted(line):
    send, tables = line
    lost = {"id": "f" * 32, "name": "lost.png"}
    with pytest.raises(ActionError, match="lost.png is no longer available") as error:
        send(start=True, event="open", text="See image", attachments=[lost])
    assert error.value.status_code == 422 and not tables
    revise = send(start=True, event="open", text="Text only")["actions"][0]["id"]
    with pytest.raises(ActionError, match="lost.png") as error:
        send(action=revise, event="reply", text="See image", attachments=[lost])
    assert error.value.status_code == 422
    # The same question still accepts the corrected reply.
    send(action=revise, event="again", text="See image", attachments=[upload("ok.png", b"3", "c")])
    assert tables["runs", "r"]["attachments"][0]["name"] == "ok.png"
