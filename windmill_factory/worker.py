"""Agent and check execution directly inside a persistent Windmill worker."""

import json
import subprocess
import sys
import os
import signal

from windmill_factory import verification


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
        k: v
        for k, v in os.environ.items()
        if k
        not in {"DATABASE_URL", "E2E_DATABASE_URL", "PRODUCTION", "PGPASSWORD", "GITHUB_TOKEN", "GH_TOKEN"}
        and not k.startswith(("WM_", "FACTORY_", "OPENAI_", "ANTHROPIC_"))
    }
    env.update(MISE_TRUSTED_CONFIG_PATHS=str(WORKDIR), GIT_TERMINAL_PROMPT="0")
    process = subprocess.Popen(
        command,
        shell=isinstance(command, str),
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
        return {"exit_code": 124, "output": "Command exceeded its time limit.", "timed_out": True}
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if process.returncode is None:
            process.communicate()
        CHILDREN.discard(process.pid)


def run_action(key, action, revision=None):
    return verification.run_action(WORKDIR, key, action, shell, revision)


def main(config, model_request):
    global WORKDIR, TIMEOUT
    WORKDIR = config["workdir"]
    TIMEOUT = config["command_timeout"]
    revision = config.get("verification_sha")
    before = list(config.get("resume", {}).get("before", []))
    records = [verification.historical(check) | {"phase": "before"} for check in before]
    for phase in ("before", "after"):
        keys = [] if phase == "before" and config.get("resume") else config.get("hooks", {}).get(phase, [])
        for key in keys:
            action = config["harness"]["actions"][key]
            record = {"phase": phase}

            def run_hook(command):
                result = shell(command)
                if phase == "before" and config["stage"] != "verify":
                    # Agent setup can provide context. Keep it out of the visit's evidence.
                    record["output"] = result["output"]
                return result

            record.update(verification.run_action(WORKDIR, key, action, run_hook, revision))
            records.append(verification.historical(record) | {"phase": phase})
            if record["outcome"] != "passed":
                return {"status": "failed", "summary": f"Skript {key} fehlgeschlagen.", "hooks": records}
            if phase == "before":
                before.append(record)
        if phase == "before":
            if before:
                config["context"]["before"] = before.copy()
            result = execute(config, model_request)
    if records:
        result["hooks"] = records
    return result


def execute(config, model_request):
    stage = config.get("role", config["stage"])
    kind = config.get("kind")
    if stage == "verify" or (kind == "script" and config.get("actions")):
        results = []
        harness = config["harness"]
        revision = config.get("verification_sha")
        for key in config.get("actions") or harness["selected"]:
            if config.get("record_line"):
                # Server-owned measurement scripts return the observation to the human gate.
                observation = {}
                def measure(command):
                    response = shell(command)
                    observation["output"] = response["output"]
                    return response
                record = verification.run_action(WORKDIR, key, harness["actions"][key], measure, None)
                record.update(observation)
            else:
                record = run_action(key, harness["actions"][key], revision)
            results.append(record)
            if record["outcome"] == "revision_changed" or (
                key.startswith("setup.") and record["outcome"] != "passed"
            ):
                break
        failures = [r["action"] for r in results if r["outcome"] != "passed"]
        passed = any(r["action"].startswith("checks.") for r in results) and not failures
        return {
            "status": "pass" if passed else "failed",
            "summary": (
                "Projektchecks bestanden."
                if passed
                else "Prüfung fehlgeschlagen: " + ", ".join(failures)
                if failures
                else "Keine Pflichtprüfung ausgeführt."
            ),
            "checks": results,
            "error_kind": "environment"
            if any(
                (r["action"].startswith("setup.") and r["outcome"] != "passed")
                or r["outcome"] in {"command_unavailable", "timeout"}
                or r["exit_code"] in {124, 126, 127}
                or r.get("environment_error")
                for r in results
            )
            else None,
        }
    if stage == "rework":
        previous = config["context"]["previous"]
        return {
            "status": "pass",
            "summary": previous["summary"],
            "findings": previous.get("findings", []),
            "checks": [verification.historical(check) for check in previous.get("checks", [])],
            "source_status": previous["status"],
        }
    if stage == "result":
        return {"status": "pass", "summary": config["message"]}
    if kind == "script":
        raise ValueError("Keine ausführbare Aktion für diese Skriptstation.")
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
    resume = config.get("resume", {})
    messages = resume.get("messages", messages)
    pending = resume.get("pending")
    for turn in range(resume.get("turn", 0), config["max_turns"]):
        if pending is None:
            config["resume"] = dict(messages=messages, turn=turn, before=config["context"].get("before", []))
            response = model_request({"messages": messages, "tools": tools})
            message = response["choices"][0]["message"]
            if response.get("_factory_pause"):
                from windmill_factory.budgets import Pause

                config["resume"]["pending"] = message
                raise Pause()
        else:
            message, pending = pending, None
        messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            content = message.get("content") or ""
            if content.startswith("```"):
                content = "\n".join(content.splitlines()[1:-1])
            result = json.loads(content)
            result.pop("checks", None)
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
