"""Run one native Claude Code or Codex session inside its own container.

The host runner starts this file as an unprivileged user. Standard library only, because a
project image may replace the rest of the environment. Every line on stdout is one event for
the Windmill worker. Private reasoning and raw provider errors are never forwarded.
"""

import base64
import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import tarfile
import threading
import time

ROOT = Path(os.environ.get("FACTORY_SESSION_ROOT", "/"))
SESSION = ROOT / "session"
WORKSPACE = ROOT / "workspace"
STATE = SESSION / "state"
ENGINE = ROOT / "engine"
LIMIT = 20000
REPAIR = (
    "Your last message was not the required JSON object. Do no further work. Return ONLY the final "
    "JSON result of this station, without any other text."
)
STATUSES = {"pass", "revise", "questions", "failed"}


class Failure(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


class Stopped(Exception):
    pass


STOP = threading.Event()


def emit(kind, **fields):
    # One write per line, because the engine request comes from another thread.
    sys.stdout.write(json.dumps({"type": kind, **fields}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def announce_engine():
    """The first docker command asks for the engine. Only the host runner can start it."""
    while not (ENGINE / "request").exists():
        time.sleep(0.3)
    emit("engine")


def clip(value):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= LIMIT else text[: LIMIT // 2] + "\n[…]\n" + text[-LIMIT // 2 :]


def final_json(text):
    """Accept the plain object, a fenced block, or an object after a closing remark."""
    decoder = json.JSONDecoder()
    found = None
    for index, char in enumerate(text or ""):
        if char != "{" or (index and text[index - 1] not in "\n \t`"):
            continue
        if found and index < found[1]:
            continue
        try:
            value, end = decoder.raw_decode(text, index)
        except ValueError:
            continue
        if isinstance(value, dict) and value.get("status") in STATUSES:
            found = value, end
    return found and found[0]


class Process:
    """A CLI with JSON lines on both pipes. Reads never block a stop request."""

    def __init__(self, command, env):
        self.child = subprocess.Popen(
            command, cwd=WORKSPACE, env=env, text=True, bufsize=1, errors="replace",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
        )
        self.lines = queue.Queue()
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.child.stdout:
            try:
                self.lines.put(json.loads(line))
            except ValueError:
                continue
        self.lines.put(None)

    def send(self, value):
        try:
            self.child.stdin.write(json.dumps(value) + "\n")
            self.child.stdin.flush()
        except (OSError, ValueError):
            raise Failure("closed") from None

    def receive(self):
        while True:
            if STOP.is_set():
                raise Stopped()
            try:
                event = self.lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if event is None:
                raise Failure("closed")
            if isinstance(event, dict):
                return event

    def close(self, interrupt=False):
        if self.child.poll() is None:
            if interrupt:
                self.child.send_signal(signal.SIGINT)
            else:
                self.child.stdin.close()
            try:
                self.child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.child.kill()
                self.child.wait()


def base_environment():
    keep = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_", "OPENAI_", "CODEX_"))}
    return keep | {"GIT_TERMINAL_PROMPT": "0", "MISE_TRUSTED_CONFIG_PATHS": str(WORKSPACE)}


def images():
    folder = SESSION / "images"
    return sorted(folder.iterdir()) if folder.is_dir() else []


# Claude Code


def claude_environment(login):
    env = base_environment() | {
        "CLAUDE_CONFIG_DIR": str(STATE),
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
    }
    if login.get("oauth"):
        env["CLAUDE_CODE_OAUTH_TOKEN"] = login["oauth"]
    else:
        env.update(ANTHROPIC_API_KEY=login["api_key"], ANTHROPIC_BASE_URL=login["base_url"])
    return env


def claude_command(request):
    command = ["claude", "-p", "--verbose", "--input-format", "stream-json", "--output-format", "stream-json"]
    command += ["--model", request["model"], "--append-system-prompt-file", str(SESSION / "system.txt")]
    if request.get("effort") in ("low", "medium", "high", "xhigh"):
        command += ["--effort", request["effort"]]
    # Repository settings and hooks could steer a later reviewer. Project rules arrive through the station prompt.
    command += ["--setting-sources", "", "--strict-mcp-config", "--no-chrome", "--disable-slash-commands"]
    # The container is the boundary. A question in the terminal could never be answered here.
    command += ["--permission-mode", "bypassPermissions"]
    return command + (["--resume", request["resume"]] if request.get("resume") else [])


def result_text(content):
    if isinstance(content, str):
        return clip(content)
    parts = []
    for block in content or []:
        parts.append(block.get("text", "") if block.get("type") == "text" else f"[{block.get('type', 'content')}]")
    return clip("\n".join(parts))


def claude(request, login):
    process = Process(claude_command(request), claude_environment(login))

    def say(text, attach=False):
        content = [{"type": "text", "text": text}]
        for path in images() if attach else []:
            data = base64.b64encode(path.read_bytes()).decode()
            content += [
                {"type": "text", "text": path.name},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
            ]
        process.send({"type": "user", "message": {"role": "user", "content": content}})

    stopped, repairs = True, 0
    try:
        say(request["prompt"], attach=not request.get("resume"))
        while True:
            event = process.receive()
            kind = event.get("type")
            if kind == "system" and event.get("subtype") == "init":
                emit("session", id=event["session_id"], model=event.get("model"))
            elif kind == "system" and event.get("subtype") == "api_retry":
                # The CLI repeats a rejected sign-in for minutes. Outages keep its own retries.
                if event.get("error") == "authentication_failed" and event.get("attempt", 0) > 1:
                    raise Failure("authentication_failed")
            elif kind == "assistant":
                if event.get("error"):
                    raise Failure(event["error"])
                message = event["message"]
                if message.get("usage"):
                    emit("usage", id=message.get("id"), model=message.get("model"), usage=message["usage"])
                for block in message.get("content", []):
                    if block["type"] == "text" and block["text"].strip():
                        emit("text", text=clip(block["text"]))
                    elif block["type"] == "tool_use":
                        emit("tool", id=block["id"], name=block["name"], input=clip(block["input"]))
            elif kind == "user" and isinstance(event.get("message", {}).get("content"), list):
                for block in event["message"]["content"]:
                    if block.get("type") == "tool_result":
                        emit("tool_result", id=block["tool_use_id"], output=result_text(block.get("content")),
                             failed=bool(block.get("is_error")))
            elif kind == "result":
                if event.get("usage"):
                    emit("segment_usage", usage=event["usage"])
                if event.get("is_error") or event.get("subtype") != "success":
                    raise Failure("turn")
                if result := final_json(event.get("result")):
                    stopped = False
                    return result
                if repairs == 2:
                    raise Failure("format")
                repairs += 1
                say(REPAIR)
    finally:
        process.close(interrupt=stopped)


# Codex


def codex_command(login):
    command = ["codex", "app-server", "-c", 'cli_auth_credentials_store="file"']
    if login.get("api_key"):
        provider = (
            '{name="Factory",base_url=' + json.dumps(login["base_url"])
            + ',env_key="FACTORY_MODEL_KEY",wire_api="responses"}'
        )
        command += ["-c", "model_providers.factory=" + provider, "-c", 'model_provider="factory"']
        command += ["-c", 'shell_environment_policy.exclude=["FACTORY_MODEL_KEY"]']
    else:
        command += ["-c", 'model_provider="openai"', "-c", 'forced_login_method="chatgpt"']
    return command


def codex_failure(error):
    info = error.get("codexErrorInfo") if isinstance(error, dict) else None
    if isinstance(info, dict) and info:
        info, detail = next(iter(info.items()))
        status = detail.get("httpStatusCode") if isinstance(detail, dict) else None
        known = {401: "authentication_failed", 402: "billing_error", 403: "authentication_failed",
                 404: "model_not_found", 429: "rate_limit"}
        if status in known:
            return known[status]
    return {
        "serverOverloaded": "overloaded", "usageLimitExceeded": "rate_limit",
        "unauthorized": "authentication_failed", "internalServerError": "server_error",
        "httpConnectionFailed": "server_error", "responseStreamConnectionFailed": "server_error",
        "responseStreamDisconnected": "server_error", "responseTooManyFailedAttempts": "server_error",
    }.get(info, "turn")


def codex_item(item, done):
    kind, key = item.get("type"), item.get("id")
    if kind == "commandExecution":
        if done:
            emit("tool_result", id=key, output=clip(item.get("aggregatedOutput") or ""), exit=item.get("exitCode"))
        else:
            emit("tool", id=key, name="shell", input=clip(item.get("command", "")))
    elif kind == "fileChange" and done:
        paths = [change.get("path") for change in item.get("changes", [])]
        emit("tool", id=key, name="edit", input=clip(paths))
        emit("tool_result", id=key, output=item.get("status", ""), failed=item.get("status") != "completed")
    elif kind == "imageView" and done:
        emit("tool", id=key, name="view_image", input=item.get("path", ""))
        emit("tool_result", id=key, output="[image]")
    elif kind == "webSearch" and done:
        emit("tool", id=key, name="web_search", input=clip(item.get("query") or ""))
    elif kind == "agentMessage" and done and item.get("text"):
        emit("text", text=clip(item["text"]))
        return item["text"]
    return None


def codex(request, login):
    env = base_environment() | {"CODEX_HOME": str(STATE)}
    if login.get("api_key"):
        env["FACTORY_MODEL_KEY"] = login["api_key"]
    else:
        path = STATE / "auth.json"
        path.write_text(json.dumps(login["auth"]))
        path.chmod(0o600)
    process = Process(codex_command(login), env)
    waiting, sequence, running = [], 0, set()

    def call(method, params):
        nonlocal sequence
        sequence += 1
        process.send({"id": sequence, "method": method, "params": params})
        while True:
            event = process.receive()
            if event.get("id") == sequence and "method" not in event:
                if "error" in event:
                    raise Failure(codex_failure(event["error"].get("data")))
                return event["result"]
            waiting.append(event)

    def start(text, attach=False):
        content = [{"type": "text", "text": text}]
        content += [{"type": "localImage", "path": str(path)} for path in (images() if attach else [])]
        effort = {"effort": request["effort"]} if request.get("effort") else {}
        return call("turn/start", {"threadId": thread, "input": content, **effort})["turn"]["id"]

    turn, thread, stopped = None, None, True
    try:
        call("initialize", {
            "clientInfo": {"name": "startup_factory", "title": "Startup Factory", "version": "0.1.0"},
            "capabilities": {"experimentalApi": True},
        })
        process.send({"method": "initialized", "params": {}})
        options = {
            "model": request["model"], "cwd": str(WORKSPACE), "approvalPolicy": "never",
            "sandbox": "danger-full-access",  # The container is the boundary.
            "developerInstructions": (SESSION / "system.txt").read_text(),
        }
        if request.get("resume"):
            opened = call("thread/resume", {"threadId": request["resume"], "excludeTurns": True, **options})
        else:
            opened = call("thread/start", options)
        thread = opened["thread"]["id"]
        emit("session", id=thread, model=opened.get("model"))
        turn, answer, repairs = start(request["prompt"], not request.get("resume")), None, 0
        while True:
            event = waiting.pop(0) if waiting else process.receive()
            method, params = event.get("method"), event.get("params", {})
            if "id" in event and method:
                process.send({"id": event["id"], "error": {"code": -32601, "message": "Not available"}})
                continue
            if params.get("threadId") != thread:
                continue
            if method == "thread/tokenUsage/updated":
                emit("thread_usage", usage=(params.get("tokenUsage") or {}).get("total"))
            elif method == "model/rerouted":
                emit("session", id=thread, model=params.get("toModel"))
            elif method in ("item/started", "item/completed"):
                item = params.get("item", {})
                if item.get("type") == "commandExecution":
                    (running.add if method == "item/started" else running.discard)(item.get("id"))
                answer = codex_item(item, method == "item/completed") or answer
            elif method == "turn/completed" and params.get("turn", {}).get("id") == turn:
                turn = None
                if params["turn"].get("status") != "completed":
                    raise Failure(codex_failure(params["turn"].get("error")))
                if result := final_json(answer):
                    stopped = False
                    return result
                if repairs == 2:
                    raise Failure("format")
                repairs, answer = repairs + 1, None
                turn = start(REPAIR)
    except Stopped:
        if turn:
            # The interrupted turn stays in the saved thread and can continue later.
            process.send({"id": "stop", "method": "turn/interrupt", "params": {"threadId": thread, "turnId": turn}})
            time.sleep(1)
        raise
    finally:
        # A server that stays open never completes its command. Codex reports no partial output.
        for key in running:
            emit("tool_result", id=key, output="[Still running when the session ended]")
        process.close(interrupt=stopped)


def archive():
    """Only files Git would consider belong to the result. Dependencies stay in the container."""
    listed = subprocess.run(
        ["git", "-C", str(WORKSPACE), "ls-files", "-co", "--exclude-standard", "-z"],
        check=True, capture_output=True, env=base_environment(),
    ).stdout.decode(errors="surrogateescape")
    out = SESSION / "out"
    out.mkdir(exist_ok=True)
    with tarfile.open(out / "workspace.tar", "w") as target:
        for name in sorted(set(filter(None, listed.split("\0")))):
            if os.path.lexists(WORKSPACE / name):
                target.add(WORKSPACE / name, arcname=name, recursive=False)
    with tarfile.open(out / "state.tar", "w") as target:
        for name in ("projects", "sessions"):
            if (STATE / name).is_dir():
                target.add(STATE / name, arcname=name)


def main():
    signal.signal(signal.SIGTERM, lambda *_: STOP.set())
    request = json.loads((SESSION / "request.json").read_text())
    login = json.loads((SESSION / "login.json").read_text())
    (SESSION / "login.json").unlink()
    STATE.mkdir(exist_ok=True)
    threading.Thread(target=announce_engine, daemon=True).start()
    try:
        result = {"claude-code": claude, "codex": codex}[request["harness"]](request, login)
        final = {"type": "result", "result": result}
    except Stopped:
        final = {"type": "stopped"}
    except Failure as error:
        final = {"type": "error", "kind": error.kind}
    try:
        archive()
    except (OSError, subprocess.SubprocessError, tarfile.TarError):
        final = {"type": "error", "kind": "workspace"}
    print(json.dumps(final, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    sys.exit(main())
