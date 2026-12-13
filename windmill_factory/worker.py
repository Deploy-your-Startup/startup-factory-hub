"""Agent and check execution directly inside a persistent Windmill worker."""

import json
import re
import subprocess
import shlex
from pathlib import Path
import xml.etree.ElementTree as ET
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
        return {"exit_code": 124, "output": "Command exceeded its time limit."}
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        if process.returncode is None:
            process.communicate()
        CHILDREN.discard(process.pid)


def report_file(relative):
    root = Path(WORKDIR).resolve()
    path = root / relative
    if path.resolve() != path or not path.resolve().is_relative_to(root):
        raise ValueError("Unsicherer Pfad zum Testbericht.")
    return path


def junit(path):
    if not path.is_file() or path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("JUnit-Bericht fehlt oder ist größer als 8 MiB.")
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    skipped = sum(case.find("skipped") is not None for case in cases)
    if (
        root.tag not in ("testsuite", "testsuites")
        or len(cases) == skipped
        or any(
            elem.tag in ("failure", "error") or int(elem.get("failures", 0)) or int(elem.get("errors", 0))
            for elem in root.iter()
        )
    ):
        raise ValueError("JUnit meldet Fehler oder keine ausgeführten Tests.")
    return {"tests": len(cases), "skipped": skipped}


def run_action(key, action):
    command = action["argv"]
    report = action.get("report")
    record = {"action": key, "command": shlex.join(command)}
    try:
        if report and report_file(report).exists():
            raise ValueError("Der Testbericht muss im aktuellen Schritt erzeugt werden.")
        result = shell(command)
        if report and result["exit_code"] == 0:
            result["report"] = junit(report_file(report))
    except OSError as error:
        result = {"exit_code": 127, "output": str(error)}
    except (ValueError, ET.ParseError) as error:
        result = {"exit_code": 1, "output": str(error)}
    return {**record, **result}


def main(config, model_request):
    global WORKDIR, TIMEOUT
    WORKDIR = config["workdir"]
    TIMEOUT = config["command_timeout"]
    records = config.get("resume", {}).get("before", [])
    if config.get("resume"):
        config["hooks"]["before"] = []
    for phase in ("before", "after"):
        for key in config.get("hooks", {}).get(phase, []):
            record = run_action(key, config["harness"]["actions"][key])
            records.append({**record, "phase": phase})
            if record["exit_code"]:
                return {"status": "failed", "summary": f"Skript {key} fehlgeschlagen.", "hooks": records}
        if phase == "before":
            if records:
                config["context"]["before"] = records.copy()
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
        for key in config.get("actions") or harness["selected"]:
            results.append(run_action(key, harness["actions"][key]))
            if key.startswith("setup.") and results[-1]["exit_code"] != 0:
                break
        failures = [r["action"] for r in results if r["exit_code"]]
        passed = any(r["action"].startswith("checks.") for r in results) and not failures
        return {
            "status": "pass" if passed else "failed",
            "summary": "Projektchecks bestanden."
            if passed
            else "Prüfung fehlgeschlagen: " + ", ".join(failures),
            "checks": results,
            "error_kind": "environment"
            if any(
                (x["action"].startswith("setup.") and x["exit_code"] != 0)
                or x["exit_code"] in {124, 126, 127}
                or re.search(
                    r"Permission denied \(os error 13\)|mounted.*noexec|mise.*not found", x["output"], re.I
                )
                for x in results
            )
            else None,
        }
    if stage == "rework":
        previous = config["context"]["previous"]
        return {
            "status": "pass",
            "summary": previous["summary"],
            "findings": previous.get("findings", []),
            "checks": previous.get("checks", []),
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
