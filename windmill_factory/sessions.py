"""Persist visible agent messages and tool activity locally, never private reasoning or credentials."""

import json
import os
import time

from windmill_factory import budgets, core, usage


def record(step, run, messages):
    project = core.get("projects", run["project_id"]) or {}
    secrets = [
        core.UI_TOKEN,
        core.INTERNAL_TOKEN,
        step.get("job_token"),
        run["provider"].get("api_key"),
        project.get("git_token"),
    ]

    secrets += [p.get("api_key") for p in run.get("station_providers", {}).values()]

    def clean(value):
        value = str(value)
        for secret in secrets:
            if secret:
                value = value.replace(secret, "[Zugangsdaten ausgeblendet]")
        return value[:40000]

    events = []
    for message in messages:
        role = message.get("role")
        if role == "user":
            try:
                context = json.loads(message.get("content", ""))
            except (ValueError, TypeError):
                context = {}
            if isinstance(context, dict) and "task" in context:
                events.append({"role": "user", "title": "Auftrag", "text": clean(context["task"])})
                if context.get("feedback"):
                    events.append(
                        {"role": "user", "title": "Deine Rückmeldung", "text": clean(context["feedback"])}
                    )
            else:
                events.append(
                    {"role": "user", "title": "Nachricht", "text": clean(message.get("content", ""))}
                )
        elif role == "assistant":
            if message.get("content"):
                events.append({"role": "assistant", "title": "Agent", "text": clean(message["content"])})
            for call in message.get("tool_calls") or []:
                function = call.get("function", {})
                events.append(
                    {
                        "role": "tool_call",
                        "title": "Werkzeug · " + clean(function.get("name", "")),
                        "text": clean(function.get("arguments", "")),
                    }
                )
        elif role == "tool":
            events.append(
                {"role": "tool", "title": "Werkzeugausgabe", "text": clean(message.get("content", ""))}
            )
    path = core.DATA / "jobs" / step["id"] / "session.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w") as handle:
        os.chmod(temporary, 0o600)
        json.dump({"events": events, "updated": time.time()}, handle, ensure_ascii=False)
    os.replace(temporary, path)


def request(step, run, payload):
    messages = payload.get("messages", [])
    record(step, run, messages)
    station = run["flow"]["stations"][step["stage"]]
    seconds = station.get("step_seconds", run["flow"]["limits"]["step_seconds"])
    provider = run.get("station_providers", {}).get(step["stage"], run["provider"])
    budgets.check(run)
    response = usage.measure(
        core.DATA / "jobs" / step["id"] / "usage",
        provider,
        run.get("pricing", usage.CATALOG),
        lambda: core.model_request(
            payload,
            {**provider, "timeout": seconds},
            write_workspace=core.DATA / "jobs" / step["id"] / "repo"
            if step["stage"] in {"specify", "implement", "frontend"}
            else None,
        ),
    )
    record(step, run, messages + [response["choices"][0]["message"]])
    response["_factory_pause"] = bool(run.get("budgets") and budgets.blocked(run))
    return response


def read(step):
    run = core.get("runs", step["run_id"])
    path = core.DATA / "jobs" / step["id"] / "session.json"
    recorded = json.loads(path.read_text()) if path.exists() else {"events": []}
    return {
        "step": core.public_step(step),
        "events": recorded["events"],
        "recorded": path.exists(),
        "messages": [m for m in run["messages"] if m["station"] == step["stage"]],
        "human_request": core.human_request(run),
    }
