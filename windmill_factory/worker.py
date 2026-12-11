"""Agent and check execution directly inside a persistent Windmill worker."""

import json
import re
import subprocess
import sys
import os
import signal


WORKDIR = None
TIMEOUT = 120
CHILDREN = set()


def clean_children():
    for pid in list(CHILDREN):
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        CHILDREN.discard(pid)


def shell(command, timeout=None):
    # Never pass the worker's Windmill job token or injected secrets to project commands.
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("WM_", "FACTORY_", "OPENAI_", "ANTHROPIC_"))
    }
    env.update(MISE_TRUSTED_CONFIG_PATHS=str(WORKDIR), GIT_TERMINAL_PROMPT="0")
    process = subprocess.Popen(
        command,
        shell=True,
        cwd=WORKDIR,
        env=env,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    CHILDREN.add(process.pid)
    try:
        output, _ = process.communicate(timeout=timeout or TIMEOUT)
        return {"exit_code": process.returncode, "output": output[-24000:]}
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "output": "Command exceeded its time limit."}
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if process.returncode is None:
            process.communicate()
        CHILDREN.discard(process.pid)


def main(config, model_request):
    global WORKDIR, TIMEOUT
    WORKDIR = config["workdir"]
    TIMEOUT = config["command_timeout"]
    stage = config["stage"]
    if stage == "verify":
        results = []
        for command in config["checks"]:
            result = shell(command, config["command_timeout"])
            results.append({"command": command, **result})
        return {
            "status": "pass" if all(x["exit_code"] == 0 for x in results) else "failed",
            "summary": "Projektchecks abgeschlossen.",
            "checks": results,
            "error_kind": "environment"
            if any(
                x["exit_code"] in {126, 127}
                or re.search(
                    r"Permission denied \(os error 13\)|mounted.*noexec|mise.*not found", x["output"], re.I
                )
                for x in results
            )
            else None,
        }
    if stage in ("result", "stop", "feedback"):
        return {"status": "pass", "summary": config["message"]}
    tools = [
        {
            "type": "function",
            "function": {
                "name": "shell",
                "description": "Read files, edit the assigned checkout, or run project checks. Stay within the assigned repository.",
                "parameters": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                    "additionalProperties": False,
                },
            },
        }
    ]
    messages = [
        {"role": "system", "content": config["prompt"]},
        {"role": "user", "content": json.dumps(config["context"], ensure_ascii=False)},
    ]
    for turn in range(config["max_turns"]):
        response = model_request({"messages": messages, "tools": tools})
        message = response["choices"][0]["message"]
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            content = message.get("content") or ""
            if content.startswith("```"):
                content = "\n".join(content.splitlines()[1:-1])
            result = json.loads(content)
            if result.get("status") not in ("pass", "failed", "revise", "questions"):
                raise ValueError("Model returned an invalid status")
            if result["status"] == "questions":
                questions = result.get("questions")
                if (
                    not isinstance(questions, list)
                    or not questions
                    or not all(
                        (isinstance(q, str) and q.strip())
                        or (
                            isinstance(q, dict)
                            and isinstance(q.get("question"), str)
                            and q["question"].strip()
                        )
                        for q in questions
                    )
                ):
                    raise ValueError("Die Station hat keine konkrete Rückfrage geliefert.")
            return result
        for call in calls:
            if call["function"]["name"] != "shell":
                raise ValueError("Unsupported tool")
            args = json.loads(call["function"]["arguments"])
            result = shell(args["command"])
            print(json.dumps({"turn": turn + 1, "tool": "shell", **result}), file=sys.stderr, flush=True)
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
    return {
        "status": "failed",
        "error_kind": "turn_limit",
        "summary": "Das Limit für Modellaufrufe wurde erreicht. Der Worker sichert die zulässigen Änderungen.",
    }
