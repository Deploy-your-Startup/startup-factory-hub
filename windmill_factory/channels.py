"""One external conversation per line and thread. The flow owns every transition."""

import hashlib
import json

from pydantic import BaseModel, Field

from . import core, factories
from .errors import ActionError


class Conversation(BaseModel):
    model_config = {"extra": "forbid"}
    factory: str = Field(pattern=r"^[a-f0-9]{12}$")
    channel: str = Field(min_length=1, max_length=180)
    actor: str = Field(min_length=1, max_length=128)
    thread: str = Field(min_length=1, max_length=180)
    event: str = Field(default="", max_length=180)
    text: str = Field(default="", max_length=16000)
    action: str = Field(default="", max_length=80)
    start: bool = False


def fingerprint(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def present(run, submitted=None):
    state = run["state"]
    station = run["flow"]["stations"].get(run["stage"], {})
    label = station.get("label", run["stage"])
    terminal = state in {"completed", "stopped", "failed", "cancelled"}
    request = core.human_request(run) or {}
    gate = run.get("gate_job_id")
    lines = [f'{label} · {state} · {run["id"]}']
    actions = {}

    def add(name, title, mode="button"):
        key = fingerprint(run["id"], gate, run.get("gate_digest"), name)
        actions[key] = dict(label=title, input=mode, operation=name)

    if submitted and gate == submitted:
        lines.append("Response received.")
    elif request.get("kind") == "questions" and gate:
        lines.append(request.get("summary"))
        for question in request["questions"]:
            lines.extend([question.get("context"), question["question"], *question["options"]])
        add("reply", "Reply", "text")
        if request.get("draft_offer") and station.get("draft_action"):
            add("request_draft", station["draft_action"])
    elif state == "awaiting_approval" and gate:
        lines.append(request.get("summary"))
        if request.get("kind") == "approval":
            repo = core.mirror(core.get("projects", run["project_id"]))
            names = core.git(repo, "ls-tree", "-r", "--name-only", run["sha"], "--", run["spec_path"])
            for name in names.splitlines():
                if name.startswith(run["spec_path"] + "/") and name.endswith(".md"):
                    lines.extend([name, core.git(repo, "show", run["sha"] + ":" + name)])
        outcomes = station.get("outcomes", station.get("next", {}))
        for name in ("approve", "revise", "reject"):
            if name in outcomes:
                add(name, name.capitalize(), "text" if name == "revise" else "button")
    elif terminal:
        lines.extend([(run.get("previous") or {}).get("summary"), run.get("pr_url")])
    elif state in {"budget_paused", "needs_input"}:
        lines.append("Open the Hub to review this request.")
    text = "\n\n".join(str(line) for line in lines if line)
    if len(text) > 24000:
        text = text[:24000] + "\nReview the complete record in the Hub."
        actions.clear()
    public = [{"id": key, "label": a["label"], "input": a["input"]} for key, a in actions.items()]
    return dict(run=run["id"], text=text, actions=public, terminal=terminal,
                revision=fingerprint(text, public)), actions


def exchange(value):
    key = fingerprint(value.factory, value.channel, value.thread)
    with core.LOCK:
        record = core.get("conversations", key)
        if not record:
            if not value.start or not value.text.strip() or not value.event or value.action:
                raise ActionError(404)
            factory = factories.require(value.factory)
            run = core.start_run(factory["project_id"], value.text, value.factory, conversation=key)
            record = core.get("conversations", key)
            record["opened_by"] = value.actor
            core.put("conversations", key, record)
        else:
            run = core.get("runs", record["run"])
        if not run or run.get("factory_id") != value.factory:
            raise ActionError(409)
        view, actions = present(run, record.get("submitted"))
        if value.start or not (value.action or value.text):
            return view
        if not value.event:
            raise ActionError(400)
        event = fingerprint(value.event)
        if event in record.get("events", {}):
            return view
        action = actions.get(value.action)
        if not action or bool(value.text.strip()) != (action["input"] == "text"):
            raise ActionError(409)
        request = core.human_request(run)
        core.decide(run["id"], action["operation"], digest=run.get("gate_digest"),
                    question_id=request.get("step_id"), feedback=value.text)
        record["submitted"] = run["gate_job_id"]
        record.setdefault("events", {})[event] = [value.actor, action["operation"]]
        core.put("conversations", key, record)
        return present(run, record["submitted"])[0]
