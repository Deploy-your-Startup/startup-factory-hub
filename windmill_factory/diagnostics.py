"""Per-visit evidence for the run view. No prompts, commands, arguments or output."""

from collections import defaultdict
import json
import time

from .monitoring import elapsed

TOOLS = {"shell", "activate_skill", "read_skill_file", "run_action",
         # Tools of native agent sessions.
         "edit", "view_image", "web_search", "Read", "Write", "Edit", "Glob", "Grep", "Task", "WebFetch", "WebSearch"}


def record(directory, name, started, result, protected=False):
    """Keep the last tool even if the worker never reaches another model request."""
    code = result.get("exit_code") if isinstance(result, dict) else None
    event = dict(started=started, seconds=round(max(0, time.time() - started), 3),
                 tool=name if not protected and name in TOOLS else "tool",
                 exit=code if type(code) is int and not protected else None)
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "tool-times.jsonl").open("a") as out:
            out.write(json.dumps(event) + "\n")
    except OSError:
        # Diagnostics must not change the result of a project action.
        pass


def tools(directory):
    path = directory / "tool-times.jsonl"
    if path.exists():
        events = []
        try:
            with path.open() as stream:
                for line in stream:
                    row = json.loads(line)
                    if not isinstance(row, dict) or row.get("tool") not in (*TOOLS, "tool"):
                        return {"source": "partial", "events": events}
                    events.append({k: row.get(k) for k in ("tool", "started", "seconds", "exit")})
        except (OSError, ValueError):
            return {"source": "partial", "events": events}
        return {"source": "timed", "events": events}

    # Historical session snapshots omit the last result when a turn limit interrupts the loop.
    try:
        events = json.loads((directory / "session.json").read_text())["events"]
        requests = results = nonzero = unavailable = 0
        for event in events:
            if event["role"] == "tool_call":
                requests += 1
            if event["role"] == "tool":
                results += 1
                try:
                    code = json.loads(event["text"]).get("exit_code")
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if type(code) is int and code:
                    nonzero += 1
                    unavailable += int(code == 127)
        return dict(source="snapshot", requests=requests, results=results,
                    nonzero=nonzero, unavailable=unavailable)
    except (OSError, ValueError, KeyError, TypeError):
        return {"source": "unknown"}


def visits(data, run, steps, calls):
    grouped = defaultdict(list)
    for call in calls:
        grouped[call["step"]].append(call)
    flow = run.get("flow", {})
    limits = flow.get("limits", {})
    rows = []
    for step in steps:
        key = step["id"]
        station = flow.get("stations", {}).get(step["stage"], {})
        result = step.get("result") or {}
        entries = grouped[key]
        rows.append(dict(
            step=key, stage=step["stage"], started=step.get("started"),
            seconds=elapsed(step.get("started"), step.get("finished")),
            queue=elapsed(step.get("created"), step.get("started")),
            outcome=result.get("status") or step.get("state"),
            reason=result.get("error_kind") or step.get("failure_code"),
            seconds_limit=station.get("step_seconds", limits.get("step_seconds")),
            turns_limit=station.get("agent_turns", limits.get("agent_turns")) if entries else None,
            tools=tools(data / "jobs" / key),
        ))
    return rows
