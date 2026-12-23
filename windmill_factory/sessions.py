"""Persist visible agent messages and tool activity locally, never private reasoning or credentials."""

import json
import os
import time

from windmill_factory import budgets, core, recovery, spending, usage


LIMIT = 40000


def credentials(step, run):
    project = core.get("projects", run["project_id"]) or {}
    secrets = [
        core.UI_TOKEN,
        core.INTERNAL_TOKEN,
        step.get("job_token"),
        run["provider"].get("api_key"),
        project.get("git_token"),
    ]

    secrets += [p.get("api_key") for p in run.get("station_providers", {}).values()]

    return [s for s in secrets if s]


def record(step, run, messages, secrets=None):
    secrets = secrets or credentials(step, run)

    def clean(value):
        value = str(value)
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[Credentials hidden]")
        return value[:LIMIT]

    protected = run.get("flow", {}).get("stations", {}).get(step["stage"], {}).get("tool_policy")
    events = []
    for message in messages:
        role = message.get("role")
        if role == "user":
            try:
                context = json.loads(message.get("content", ""))
            except (ValueError, TypeError):
                context = {}
            if isinstance(context, dict) and "task" in context:
                events.append({"role": "user", "title": "Order", "text": clean(context["task"])})
                if context.get("feedback"):
                    events.append(
                        {"role": "user", "title": "Your feedback", "text": clean(context["feedback"])}
                    )
            else:
                events.append(
                    {"role": "user", "title": "Message", "text": clean(message.get("content", ""))}
                )
        elif role == "assistant":
            if message.get("content"):
                events.append({"role": "assistant", "title": "Agent", "text": clean(message["content"])})
            for call in message.get("tool_calls") or []:
                function = call.get("function", {})
                events.append(
                    {
                        "role": "tool_call",
                        "title": "Tool · " + clean(function.get("name", "")) if not protected else "Tool request",
                        "text": clean(function.get("arguments", "")) if not protected else "See tool activity.",
                    }
                )
        elif role == "tool":
            events.append(
                {"role": "tool", "title": "Tool output", "text": clean(message.get("content", ""))}
            )
    path = core.DATA / "jobs" / step["id"] / "session.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as handle:
        os.chmod(temporary, 0o600)
        json.dump({"events": events, "updated": time.time()}, handle, ensure_ascii=False)
    os.replace(temporary, path)


def request(step, run, payload, *, write_workspace=None, remaining=None):
    messages = payload.get("messages", [])
    record(step, run, messages)
    station = run["flow"]["stations"][step["stage"]]
    seconds = station.get("step_seconds", run["flow"]["limits"]["step_seconds"])
    provider = run.get("station_providers", {}).get(step["stage"], run["provider"])

    def send(selected, repeated):
        # A repeated request is a paid request. Other orders may have used the shared limits meanwhile.
        budgets.check(run)
        return usage.measure(
            core.DATA / "jobs" / step["id"] / "usage",
            selected,
            run.get("pricing", usage.CATALOG),
            lambda: core.model_request(
                payload, {**selected, "_tool_gate": True}
                if station.get("tool_policy") else selected, write_workspace=write_workspace,
            ),
            retry="connection" if repeated else (step.get("recovery") or {}).get("reason"),
            record=lambda entry: spending.record(run, entry),
        )

    def call(selected):
        return recovery.reconnect(
            selected["timeout"], lambda left, repeated: send({**selected, "timeout": left}, repeated)
        )

    if remaining:
        response = recovery.request(step, provider, run["recovery"][step["stage"]], remaining, call)
    else:
        response = call({**provider, "timeout": seconds})
    record(step, run, messages + [response["choices"][0]["message"]])
    response["_factory_pause"] = bool(run.get("budgets") and budgets.blocked(run))
    return response


def events(step):
    """Recorded messages of one visit, or None when nothing was recorded."""
    path = core.DATA / "jobs" / step["id"] / "session.json"
    return json.loads(path.read_text())["events"] if path.exists() else None


def read(step):
    run = core.get("runs", step["run_id"])
    recorded = events(step)
    return {
        "step": core.public_step(step),
        "events": recorded or [],
        "recorded": recorded is not None,
        "messages": [m for m in run["messages"] if m["station"] == step["stage"]],
        "human_request": core.human_request(run),
    }
