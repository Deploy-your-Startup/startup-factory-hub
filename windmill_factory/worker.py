"""Agent and check execution directly inside a persistent Windmill worker."""

from contextvars import ContextVar
import json
import subprocess
import sys
import os
import signal
import shutil
from contextlib import contextmanager
from pathlib import Path
import tempfile
import time
import uuid

from windmill_factory import order_runner, verification


ORDER = ContextVar("order", default=None)
ENGINE = ContextVar("engine", default=None)
SANDBOX = ContextVar("sandbox", default=None)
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
    if order_runner.enabled():
        return order_runner.run(ORDER.get(), WORKDIR, command, timeout or TIMEOUT)
    if settings := SANDBOX.get():
        from .sandbox import run
        return run(WORKDIR, command, settings, timeout or TIMEOUT)
    # Never pass the worker's Windmill job token or injected secrets to project commands.
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {"DATABASE_URL", "E2E_DATABASE_URL", "PRODUCTION", "PGPASSWORD", "GITHUB_TOKEN", "GH_TOKEN"}
        and not k.startswith(("WM_", "FACTORY_", "OPENAI_", "ANTHROPIC_", "CLAUDE_"))
    }
    env.update(MISE_TRUSTED_CONFIG_PATHS=str(WORKDIR), GIT_TERMINAL_PROMPT="0")
    if engine := ENGINE.get():
        env.update(DOCKER_HOST=engine[0], JOB_ENGINE_REQUEST=engine[1])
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


def station_action(config, key, action, run, revision):
    """Keep the output of a failed command for the owner. The evidence for later stations never contains it."""
    from . import disk

    seen = []

    def observe(command):
        response = run(command)
        seen.append(response["output"])
        return response

    record = verification.run_action(WORKDIR, key, action, observe, revision)
    if record["outcome"] != "passed" and seen:
        if keep := config.get("failed_output"):
            keep(key, seen[-1])
        if record["outcome"] == "exit_nonzero" and disk.exhausted(seen[-1]):
            raise disk.Full()
    return record


@contextmanager
def job_engine():
    """Only materialize the private daemon on the first Docker CLI invocation."""
    root = Path("/run/factory-engines")
    if order_runner.enabled() or SANDBOX.get() or not root.is_dir():
        yield
        return
    queue = Path(os.environ["FACTORY_DATA"]) / "sandbox-queue"
    queue.mkdir(exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=queue, prefix="engine-") as task:
        directory = root / uuid.uuid4().hex
        directory.mkdir(mode=0o700)
        os.chown(directory, 1000, 1000)
        token = ENGINE.set(("unix://" + str(directory / "docker.sock"), task))
        try:
            yield
        finally:
            ENGINE.reset(token)
            # Removing the request releases the host lease, also after command timeouts.
            shutil.rmtree(directory, ignore_errors=True)


def main(config, model_request, *, script=None):
    settings = config.get("sandbox", {})
    order = ORDER.set(config.get("tool_binding", {}).get("run_id"))
    token = SANDBOX.set(settings if settings.get("enabled") else None)
    try:
        with job_engine():
            return run_station(config, model_request, script)
    finally:
        ORDER.reset(order)
        SANDBOX.reset(token)


def run_station(config, model_request, script):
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
                if phase == "before" and config.get("kind", "agent") == "agent":
                    # Agent setup can provide context. Keep it out of the visit's evidence.
                    record["output"] = result["output"]
                return result

            record.update(station_action(config, key, action, run_hook, revision))
            records.append(verification.historical(record) | {"phase": phase})
            if record["outcome"] != "passed":
                return {"status": "failed", "summary": f"Script {key} failed.", "hooks": records}
            if phase == "before":
                before.append(record)
        if phase == "before":
            if before:
                config["context"]["before"] = before.copy()
            result = execute(config, model_request, script)
            from . import station_outputs
            station_outputs.check(config, result, shell)
    if records:
        result["hooks"] = records
    return result


def execute(config, model_request, script):
    # Old direct worker clients omitted kind. Flow jobs always pin it in the snapshot.
    kind = config.get("kind", "script" if model_request is None else "agent")
    if kind == "script":
        return script(config) if script else execute_actions(config)
    if kind != "agent":
        raise ValueError("This worker runs agents and scripts only.")
    return execute_agent(config, model_request)


def execute_actions(config):
    harness = config["harness"]
    selected = config.get("actions", harness.get("selected"))
    if not selected:
        raise ValueError("No executable action for this script station.")
    capture = config.get("capture_output", selected if config.get("record_line") else [])
    revision = config.get("verification_sha")
    results = []
    for key in selected:
        observation = {}

        def run_command(command):
            response = shell(command)
            if key in capture:
                observation["output"] = response["output"]
            return response

        record = station_action(config, key, harness["actions"][key], run_command, revision)
        results.append(record | observation)
        if record["outcome"] == "revision_changed" or (
            key.startswith("setup.") and record["outcome"] != "passed"
        ):
            break
    failures = [r["action"] for r in results if r["outcome"] != "passed"]
    missing_check = config.get("require_checks", True) and not any(
        result["action"].startswith("checks.") for result in results
    )
    passed = not failures and not missing_check
    return {
        "status": "pass" if passed else "failed",
        "summary": (
            "Project checks passed."
            if passed
            else "Check failed: " + ", ".join(failures)
            if failures
            else "No mandatory check was run."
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


def agent_result(result):
    """Accept only the model's own fields. Evidence always comes from the Factory."""
    if not isinstance(result, dict):
        raise ValueError("Model returned an invalid status")
    for field in (
        "harness_events", "checks", "hooks", "verification_sha", "verification_block", "delivery",
        "candidate_sha", "verified_sha", "branch", "error_kind",
    ):
        result.pop(field, None)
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
            raise ValueError("The station did not provide a specific question.")
    return result


MAX_VIEWED = 8


def view_image(config, path):
    """Show one local image to the model from its next request on. The latest images replace older ones."""
    from .attachments import MAX_SHOWN_BYTES, image_type

    if not isinstance(path, str) or not path:
        return {"error": "Give the path of one image."}
    file = Path(WORKDIR, path)
    try:
        if not file.is_file():
            return {"error": "This file does not exist."}
        if file.stat().st_size > MAX_SHOWN_BYTES:
            return {"error": f"Images can have at most {MAX_SHOWN_BYTES // 1024 ** 2} MB. Create a smaller copy."}
        data = file.read_bytes()
    except (OSError, ValueError):
        return {"error": "This file could not be read."}
    if not image_type(data):
        return {"error": "Only PNG, JPEG, WebP and GIF can be shown. Convert the file first."}
    viewed = config.setdefault("viewed_images", {})
    viewed.pop(path, None)
    viewed[path] = data
    while len(viewed) > MAX_VIEWED:
        viewed.pop(next(iter(viewed)))
    return {"shown": path, "note": f"The image is part of the next message. The last {MAX_VIEWED} images stay visible."}


def execute_agent(config, model_request):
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
    from .harness import Runtime

    if ENGINE.get() and config.get("access", {}).get("tools") is None:
        tools[0]["function"]["description"] += (
            " Docker Compose is available on demand for this station. Use docker build and named volumes."
            " Run the application and exercise relevant browser flows when checking UI changes."
        )
    runtime = Runtime(config, shell)
    station_tools = config.get("tool_station", {})
    # A sandboxed command has its own files. A tool policy approves shell commands and declared actions only.
    can_view = (runtime.access.get("tools") is None and not SANDBOX.get() and not order_runner.enabled()
                and not station_tools.get("tool_policy") and "tools" not in station_tools)
    if can_view:
        tools.append({
            "type": "function",
            "function": {
                "name": "view_image",
                "description": "Look at a local PNG, JPEG, WebP or GIF, for example a screenshot or a rendered page.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
            },
        })
    if runtime.packages:
        if not config.get("resume"):
            config["context"]["active_packages"] = [
                runtime.invoke("activate_skill", {"id": key}) for key in runtime.missing()
            ]
            config["context"]["available_packages"] = {
                k: v for k, v in runtime.catalog().items() if k not in runtime.active
            }
        if runtime.missing():
            raise ValueError("A mandatory package was not activated in the saved revision.")
        config["prompt"] += ("\nThe harness already activated context.active_packages. Follow their instructions "
                             "within the station policy and JSON format.")
        if not config.get("native_session"):
            config["prompt"] += (" Call activate_skill only for optional packages. Use read_skill_file "
                                 "for references and run_action for permitted scripts.")
    if native := config.get("native_session"):
        result = native(config, runtime)
        if runtime.access:
            result["harness_events"] = runtime.events
        return result
    if runtime.access.get("tools") is not None:
        config["prompt"] = config["prompt"].replace("You have a shell tool in an isolated checkout.", "")
        config["prompt"] += "\nNo free shell. Use only declared tools. Project actions have fixed arguments."
    messages = [
        {"role": "system", "content": config["prompt"]},
        {"role": "user", "content": json.dumps(config["context"], ensure_ascii=False)},
    ]
    resume = config.get("resume", {})
    messages = resume.get("messages", messages)
    from . import tool_gate
    pending = resume.get("pending")
    offset = resume.get("tool_offset", 0)
    for path in resume.get("viewed", []) if can_view else []:
        view_image(config, path)
    for turn in range(resume.get("turn", 0), config["max_turns"]):
        if pending is None:
            config["resume"] = dict(messages=messages, turn=turn, before=config["context"].get("before", []),
                                    viewed=list(config.get("viewed_images", {})))
            if runtime.access:
                config["resume"]["harness_events"] = runtime.events.copy()
            payload = {"messages": messages, "tools": runtime.tools(tools)}
            if images := {**(config.get("review_images") or {}), **config.get("viewed_images", {})}:
                payload["review_images"] = images
            response = model_request(payload)
            message = response["choices"][0]["message"]
            if response.get("_factory_pause"):
                from windmill_factory.budgets import Pause

                config["resume"]["pending"] = message
                raise Pause()
        else:
            message, pending = pending, None
        if not offset:
            messages.append(message)
        calls = message.get("tool_calls") or []
        if not calls:
            content = message.get("content") or ""
            if content.startswith("```"):
                content = "\n".join(content.splitlines()[1:-1])
            result = agent_result(json.loads(content))
            if runtime.access:
                result["harness_events"] = runtime.events
            check = config.get("check_result")
            if check and result["status"] == "pass" and turn + 1 < config["max_turns"] and (found := check(result)):
                messages.append({"role": "user", "content": "Correct this and return the complete JSON again: " + " ".join(found)})
                continue
            return result
        if offset and not 0 < offset <= len(calls):
            raise ValueError("Invalid pending tool position.")
        for index, call in enumerate(calls):
            if offset and index < offset - 1:
                continue
            name = call["function"]["name"]
            args = json.loads(call["function"]["arguments"])
            try:
                refused = tool_gate.check(config, runtime, name, args)
            except tool_gate.Pause:
                config["resume"].update(messages=messages, turn=turn, pending=message,
                                        tool_offset=index + 1, harness_events=runtime.events.copy())
                raise
            started = time.time()
            if refused is not None:
                result = refused
            elif (name == "shell" and runtime.access.get("tools") is None and not runtime.missing()
                  and "tools" not in config.get("tool_station", {})):
                result = shell(args["command"])
                print(json.dumps({"turn": turn + 1, "tool": "shell", **result}), file=sys.stderr, flush=True)
            elif name == "view_image" and can_view and not runtime.missing():
                result = view_image(config, args.get("path"))
            else:
                result = runtime.invoke(name, args)
            if config.get("tool_timing") and refused is None:
                config["tool_timing"](name, started, result)
            if note := config.pop("tool_feedback", ""):
                result = {**result, "feedback": note}
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result)})
        offset = 0
    return {
        "status": "failed",
        "error_kind": "turn_limit",
        **({"harness_events": runtime.events} if runtime.access else {}),
        "summary": "The limit for model calls has been reached. The worker is saving the allowed changes.",
    }
