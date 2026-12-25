"""Private stdio clients for Codex-managed authentication and model turns.

The Factory owns tool execution. Codex receives only declared dynamic tools,
with environment access disabled; a tool request returns to the existing
Factory loop, which supplies the tool result in the next conversation snapshot.
"""

import collections
import json
import os
import queue
import re
import subprocess
import threading
import time

from windmill_factory import core, recovery

RESOURCE = "https://chatgpt.com/backend-api/codex"


def stopped(message):
    """Codex ended before it answered. The recorded kind separates this from a lost network connection."""
    lost = recovery.ConnectionLost(message)
    lost.kind = "codexStopped"
    return lost


def home_for(account_id):
    if not isinstance(account_id, str) or not re.fullmatch(r"[a-f0-9]{32}", account_id):
        raise ValueError("Invalid ChatGPT access.")
    root = core.DATA / "codex"
    root.mkdir(mode=0o700, exist_ok=True)
    root.chmod(0o700)
    home = root / account_id
    home.mkdir(mode=0o700, exist_ok=True)
    home.chmod(0o700)
    return home


class Client:
    def __init__(self, account_id):
        self.home = home_for(account_id)
        workspace = self.home / "workspace"
        workspace.mkdir(mode=0o700, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("OPENAI_", "CODEX_"))}
        env["CODEX_HOME"] = str(self.home)
        self.events = collections.deque()
        self.incoming = queue.Queue()
        self.sequence = 0
        self.close_lock = threading.Lock()
        self.closed = False
        try:
            self.process = subprocess.Popen(
                [
                    "codex",
                    "app-server",
                    "-c",
                    'cli_auth_credentials_store="file"',
                    "-c",
                    'model_provider="openai"',
                    "-c",
                    'forced_login_method="chatgpt"',
                    "-c",
                    'web_search="disabled"',
                    "-c",
                    "features.shell_tool=false",
                ],
                cwd=workspace,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        except FileNotFoundError:
            raise ValueError(
                "Codex is missing on the Factory Hub server. Please install Codex."
            ) from None
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        try:
            self.request(
                "initialize",
                {
                    "clientInfo": {"name": "startup_factory", "title": "Startup Factory", "version": "0.1.0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            self.send({"method": "initialized", "params": {}})
        except Exception:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.process.stdout:
                try:
                    event = json.loads(line)
                    # Raw item notifications may include prompts or private reasoning.
                    # Only the completion receipt is needed before a tool returns.
                    if event.get("method") == "rawResponseItem/completed":
                        continue
                    if event.get("method") == "rawResponse/completed":
                        params = event.get("params", {})
                        event["params"] = {key: params.get(key) for key in ("threadId", "turnId", "usage")}
                    self.incoming.put(event)
                except ValueError:
                    continue
        finally:
            self.incoming.put(None)

    def send(self, message):
        try:
            self.process.stdin.write(json.dumps(message) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise stopped("The connection to Codex was closed. Please try again.") from None

    def _receive(self, timeout):
        try:
            message = self.incoming.get(timeout=max(0, timeout))
        except queue.Empty:
            raise recovery.ResponseTimeout("Codex did not respond in time. Please try again.") from None
        if message is None:
            raise stopped("Codex has stopped. Please reconnect.")
        return message

    def request(self, method, params=None, timeout=30):
        self.sequence += 1
        request_id = self.sequence
        self.send({"id": request_id, "method": method, "params": params or {}})
        deadline = time.monotonic() + timeout
        while True:
            message = self._receive(deadline - time.monotonic())
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    # Server errors can include credentials or internal URLs. Do not forward them to the UI.
                    if method in {"turn/start", "thread/start"} and recovery.capacity(message["error"]):
                        raise recovery.Capacity("Model at capacity.")
                    if method == "account/login/start":
                        raise ValueError(
                            "The device code sign-in could not be started. Enable it in your "
                            "ChatGPT security settings or ask your workspace admin. "
                            "Also check the connection to OpenAI and your Codex version."
                        )
                    rejected = ValueError(
                        "Codex could not complete the request. Please check access and model."
                    )
                    # Our own method name is safe to record. The server's message is not.
                    rejected.kind = "rejected " + method
                    raise rejected
                return message["result"]
            if "id" in message and "method" in message and method != "turn/start":
                self.reject(message)
            else:
                self.events.append(message)

    def event(self, timeout):
        return self.events.popleft() if self.events else self._receive(timeout)

    def reject(self, message):
        self.send({"id": message["id"], "error": {"code": -32601, "message": "Not supported by Factory"}})

    def close(self):
        with self.close_lock:
            if self.closed:
                return
            self.closed = True
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=3)
            self.reader.join(timeout=3)
            self.process.stdin.close()
            self.process.stdout.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def require_account(client):
    # Codex manages token renewal. Forcing renewal on every tool turn races
    # other stations using the same account.
    account = client.request("account/read", {"refreshToken": False}).get("account")
    if not account or account.get("type") != "chatgpt":
        raise ValueError("Please sign in with ChatGPT again for this access.")
    return account


def models(provider, *, efforts=None):
    with Client(provider["oauth_id"]) as client:
        require_account(client)
        result, cursor, seen = [], None, set()
        while True:
            page = client.request("model/list", {"cursor": cursor, "limit": 100, "includeHidden": False})
            for model in page["data"]:
                if model.get("hidden") or not model.get("model"):
                    continue
                result.append(model["model"])
                if efforts is not None and "supportedReasoningEfforts" in model:
                    efforts[model["model"]] = [
                        option["reasoningEffort"] for option in model["supportedReasoningEfforts"]
                    ]
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if cursor in seen:
                raise ValueError("Codex returned an invalid model list.")
            seen.add(cursor)
        if not result:
            raise ValueError("No models are available for this Codex access.")
        return list(dict.fromkeys(result))


def turn_usage(event, thread, turn):
    params = event.get("params", {})
    if params.get("threadId") != thread or params.get("turnId") != turn:
        return None
    # In 0.167 the thread total can be deferred until after tool resolution.
    # Each request uses one ephemeral thread. Never add both receipts.
    if event.get("method") == "rawResponse/completed":
        return params.get("usage")
    if event.get("method") == "thread/tokenUsage/updated":
        return (params.get("tokenUsage") or {}).get("total")


def trailing_usage(client, thread, turn, deadline):
    # A tool request can race the usage notification. This client is about to close.
    # Never acknowledge or execute a tool, or turn a missing metric into a failed call.
    until = min(deadline, time.monotonic() + 1.0)
    while (remaining := until - time.monotonic()) > 0:
        try:
            event = client.event(remaining)
        except ValueError:
            break
        if counts := turn_usage(event, thread, turn):
            return counts


def completion(provider, payload, *, write_workspace=None):
    from .providers import image_blocks

    tools = {t["function"]["name"]: t["function"] for t in payload.get("tools", [])}
    system = "\n\n".join(m["content"] for m in payload["messages"] if m["role"] == "system")
    history = [m for m in payload["messages"] if m["role"] != "system"]
    with Client(provider["oauth_id"]) as client:
        require_account(client)
        started = client.request(
            "thread/start",
            {
                "model": provider["model"],
                "modelProvider": "openai",
                "ephemeral": True,
                "experimentalRawEvents": True,
                "approvalPolicy": "never",
                "sandbox": "workspace-write" if write_workspace else "read-only",
                **({"cwd": str(write_workspace)} if write_workspace else {}),
                "environments": [],
                "baseInstructions": system or "Follow the user request.",
                "developerInstructions": (
                    "Continue the conversation supplied as JSON messages. Its roles, previous tool calls and "
                    "tool results describe the conversation so far. Do not repeat completed tool calls. "
                    "Use only the supplied Factory tools. The Factory executes tools and enforces approvals."
                ),
                "dynamicTools": [
                    {
                        "type": "function",
                        "name": name,
                        "description": t.get("description", ""),
                        "inputSchema": t["parameters"],
                    }
                    for name, t in tools.items()
                ],
            },
        )
        thread = started["thread"]["id"]
        # The server resolves model aliases at thread start. A reroute can supersede it.
        resolved = started.get("model")
        turn = client.request(
            "turn/start",
            {
                "threadId": thread,
                **({"effort": provider["effort"]} if provider.get("effort") else {}),
                "environments": [],
                "input": [
                    {"type": "text", "text": json.dumps(history, ensure_ascii=False)},
                    *image_blocks(payload.get("review_images", {}), "codex"),
                ],
            },
        )["turn"]["id"]
        usage = None
        deadline, content, acted = time.monotonic() + provider.get("timeout", 180), [], False
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise recovery.ResponseTimeout("Codex did not respond in time.")
            try:
                event = client.event(remaining)
            except recovery.ConnectionLost as error:
                if acted:
                    raise ValueError(str(error)) from None
                raise
            params = event.get("params", {})
            method = event.get("method")
            if (method == "model/rerouted" and params.get("threadId") == thread
                    and params.get("turnId") == turn):
                resolved = params.get("toModel")
            usage = turn_usage(event, thread, turn) or usage
            if "id" in event and method:
                if (
                    method == "item/tool/call"
                    and params.get("threadId") == thread
                    and params.get("turnId") == turn
                    and params.get("tool") in tools
                    and not params.get("namespace")
                ):
                    # Return control to the existing Factory tool loop without executing anything here.
                    return {
                        "model": resolved, "usage": usage or trailing_usage(client, thread, turn, deadline),
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "\n".join(content) or None,
                                    "tool_calls": [
                                        {
                                            "id": params["callId"],
                                            "type": "function",
                                            "function": {
                                                "name": params["tool"],
                                                "arguments": json.dumps(params["arguments"]),
                                            },
                                        }
                                    ],
                                }
                            }
                        ],
                    }
                client.reject(event)
                if (provider.get("_tool_gate") and method == "item/tool/call"
                        and params.get("threadId") == thread and params.get("turnId") == turn):
                    from .tool_gate import unavailable
                    denied = unavailable(params["callId"], params.get("tool", "unknown"))
                    message = {"role": "assistant", "content": None, "tool_calls": [denied]}
                    return {"model": resolved, "usage": usage or trailing_usage(client, thread, turn, deadline), "choices": [{"message": message}]}
                raise ValueError("Codex requested a tool that has not been approved.")
            if params.get("threadId") != thread:
                continue
            if method == "error" and params.get("turnId") == turn and recovery.capacity(params.get("error")):
                raise recovery.Capacity("Model at capacity.")
            if method == "item/completed" and params.get("turnId") == turn:
                item = params.get("item", {})
                acted |= item.get("type") not in ("agentMessage", "reasoning", "userMessage")
                if item.get("type") == "agentMessage" and item.get("text"):
                    content.append(item["text"])
            if method == "turn/completed" and params.get("turn", {}).get("id") == turn:
                if recovery.capacity(params["turn"].get("error")):
                    raise recovery.Capacity("Model at capacity.")
                if not acted and recovery.connection(params["turn"].get("error")):
                    lost = recovery.ConnectionLost("The connection to the model was interrupted.")
                    lost.kind = recovery.error_kind(params["turn"].get("error"))
                    raise lost
                if params["turn"].get("status") != "completed" or not content:
                    raise recovery.TurnFailed(
                        "Codex could not complete the model response. Please try again.",
                        params["turn"].get("error"),
                    )
                return {
                    "model": resolved, "usage": usage or trailing_usage(client, thread, turn, deadline),
                    "choices": [{"message": {"role": "assistant", "content": "\n".join(content)}}],
                }
