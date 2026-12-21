"""Decide at the dispatch boundary, before an optional project command can run."""

import hashlib
import json
import re
import uuid

from . import tool_policy


class Pause(Exception):
    def __init__(self, request):
        super().__init__("A tool decision is required.")
        self.request = request


def record(run_id, job_id, event):
    from . import core

    with core.LOCK:
        run = core.get("runs", run_id)
        if run.get("step") != job_id or run["state"] != "running":
            raise ValueError("This tool visit has ended.")
        if "tool_counts" in run:
            counts = run["tool_counts"]
            decision = event["decision"]
            counts[decision] = counts.get(decision, 0) + 1
        run["tool_events"] = (run.get("tool_events", []) + [event])[-200:]
        core.put("runs", run_id, run)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def label(name):
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,62}", name) and not sensitive(name):
        return name
    return "Unregistered tool"


def sensitive(text):
    return bool(re.search(
        r"(?i)secret|token|password|passwd|authorization|bearer|private.key|api.key|credential|"
        r"gh[pousr]_|github_pat_|sk-|xox[baprs]-|://|[A-Za-z0-9_+/=-]{32,}", text
    ))


def preview(command):
    if not isinstance(command, str) or not command or len(command) > 1600 or sensitive(command):
        return None
    # Quote control characters, invisible direction changes and newlines unambiguously.
    return command if command.isascii() and command.isprintable() else json.dumps(command, ensure_ascii=True)


def check(config, runtime, name, args):
    """Return a refusal for the model, None to dispatch, or pause before side effects."""
    station = config.get("tool_station", {})
    if not station.get("tool_policy"):
        return None
    available = {item["function"]["name"] for item in runtime.tools([])}
    if name in available and name in ("activate_skill", "read_skill_file", "read_project_input"):
        return None
    key, display, command = "unknown", label(name), None
    if name == "unavailable" and isinstance(args, dict) and isinstance(args.get("tool"), str):
        display = label(args["tool"])
    if isinstance(args, dict) and not runtime.missing():
        if (name == "shell" and runtime.access.get("tools") is None
                and set(args) == {"command"} and isinstance(args["command"], str)):
            key, command = name, args["command"]
        elif (name == "run_action" and set(args) == {"id"} and args["id"] in runtime.actions):
            key = display = args["id"]
            command = json.dumps(runtime.harness["actions"][key]["argv"], ensure_ascii=True)
    rule = tool_policy.resolve(station, key)
    binding = config["tool_binding"]
    digest = fingerprint([binding, name, args, command])
    shown = preview(command) if key == "shell" else command if command and preview(command) else None
    masked = config.get("tool_sensitive", lambda _: False)
    if masked(display):
        display = "Tool name hidden"
    if command and masked(command):
        shown = None
    eligible = key != "unknown" and rule == "ask" and bool(shown)
    description = shown or ("Unregistered tool. No command can run." if key == "unknown"
                            else "Arguments hidden. Request a narrower command.")
    event = dict(stage=binding["stage"], tool=display, preview=description)
    answer = config.pop("tool_answer", None)
    feedback = ""
    if answer:
        if (answer["digest"] != digest or answer["id"] != config["resume"].get("tool_id")
                or rule not in ("ask", "pause")):
            raise ValueError("The pending tool call changed.")
        decision = answer["action"]
        if decision != "tool_deny" and (not eligible or decision not in ("tool_once", "tool_run")):
            raise ValueError("This tool cannot be authorized.")
        feedback = answer.get("feedback") or ""
        config["tool_feedback"] = feedback
    elif eligible and digest in config.get("tool_grants", []):
        decision = "remembered"
    elif rule in ("ask", "pause"):
        request = dict(**event, id=uuid.uuid4().hex, digest=digest, can_allow=eligible, can_remember=eligible)
        config["resume"]["tool_id"] = request["id"]
        raise Pause(request)
    else:
        decision = rule
    config["tool_record"](dict(**event, decision=decision))
    if decision == "tool_run" and digest not in config.get("tool_grants", []):
        config.setdefault("tool_grants", []).append(digest)
    if decision in ("deny", "tool_deny"):
        return {"error": "Tool denied. Use an available Factory tool or report the limitation.",
                "feedback": feedback, "exit_code": 126}
    return None


def unavailable(call_id, name):
    """Report only the untrusted tool name. It can never become a valid dispatch."""
    return {"id": call_id, "type": "function",
            "function": {"name": "unavailable", "arguments": json.dumps({"tool": label(name)})}}
