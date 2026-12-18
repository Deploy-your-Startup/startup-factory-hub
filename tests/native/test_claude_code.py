"""The real Claude Code CLI against a local Anthropic boundary. No account, no billing."""

import base64
import json
import os
import shutil
import sys
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from windmill_factory import browser_login, claude_client, connections, core, model_registry, providers, usage

REAL = shutil.which("claude")
needs_cli = pytest.mark.skipif(not REAL, reason="Claude Code is not installed")
PROVIDER = {"protocol": "claude", "base_url": claude_client.RESOURCE, "model": "claude-sonnet-5-5", "timeout": 60}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a project file",
            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
        },
    }
]
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
MESSAGES = [
    {"role": "system", "content": "You are the plan review."},
    {"role": "user", "content": "Read the plan."},
]


class Boundary(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.requests.append((dict(self.headers), body))
        if self.server.status != 200:
            self.send_response(self.server.status)
            self.send_header("content-type", "application/json")
            self.send_header("x-should-retry", "false")
            self.end_headers()
            error = {"type": self.server.error, "message": "private-detail"}
            self.wfile.write(json.dumps({"type": "error", "error": error}).encode())
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.event(
            "message_start",
            message={
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                "stop_reason": None, "stop_sequence": None,
                "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "cache_creation_input_tokens": 5,
                          "output_tokens": 1},
            },
        )
        for index, block in enumerate(self.server.blocks):
            if block["type"] == "text":
                start, delta = {**block, "text": ""}, {"type": "text_delta", "text": block["text"]}
            else:
                start = {**block, "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            self.event("content_block_start", index=index, content_block=start)
            self.event("content_block_delta", index=index, delta=delta)
            self.event("content_block_stop", index=index)
        stop = "tool_use" if any(b["type"] == "tool_use" for b in self.server.blocks) else "end_turn"
        self.event("message_delta", delta={"stop_reason": stop, "stop_sequence": None}, usage={"output_tokens": 42})
        self.event("message_stop")

    def event(self, kind, **value):
        self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **value})}\n\n".encode())


@contextmanager
def boundary(tmp_path, monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Boundary)
    server.requests, server.blocks, server.status, server.error = [], [], 200, ""
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # The Hub removes inherited addresses and keys. Only this wrapper points the real CLI at the boundary.
    folder = tmp_path / "bin"
    folder.mkdir()
    wrapper = folder / "claude"
    wrapper.write_text(
        f"#!{sys.executable}\nimport os, sys\n"
        "assert not any(k.startswith(('ANTHROPIC_', 'WM_')) for k in os.environ)\n"
        f"assert os.environ['CLAUDE_CONFIG_DIR'] == {str(tmp_path / 'claude')!r}\n"
        f"os.environ.update(ANTHROPIC_BASE_URL='http://127.0.0.1:{server.server_port}', "
        "ANTHROPIC_AUTH_TOKEN='synthetic', CLAUDE_CODE_MAX_RETRIES='0')\n"
        f"os.execv({REAL!r}, ['claude', *sys.argv[1:]])\n"
    )
    wrapper.chmod(0o755)
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-be-used")
    monkeypatch.setenv("WM_TOKEN", "must-not-leak")
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def call(number, path, name="mcp__factory__read_file"):
    return {"type": "tool_use", "id": f"toolu_{number}", "name": name, "input": {"path": path}}


@needs_cli
def test_turn_returns_tool_requests_to_the_factory(tmp_path, monkeypatch):
    with boundary(tmp_path, monkeypatch) as server:
        # GIVEN a station whose model asks for two project files
        server.blocks = [{"type": "text", "text": "Reading."}, call(1, "plan.md"), call(2, "README.md")]
        result = providers.chat_completion(
            PROVIDER | {"effort": "high"},
            {"messages": MESSAGES, "tools": TOOLS, "review_images": {"after.png": PNG}},
        )
        # THEN the Factory receives both requests after one model call, and Claude Code ran nothing
        (headers, body), = server.requests
        message = result["choices"][0]["message"]
        assert message["content"] == "Reading."
        assert [(c["id"], c["function"]["name"], json.loads(c["function"]["arguments"])) for c in message["tool_calls"]] == [
            ("toolu_1", "read_file", {"path": "plan.md"}), ("toolu_2", "read_file", {"path": "README.md"}),
        ]
        assert usage.tokens(result["usage"], "claude") == dict(
            input=125, output=42, cached=20, cache_write=5, reasoning=0, total=167
        )
        assert result["model"] == body["model"] == "claude-sonnet-5-5" and "total_cost_usd" not in result
        assert body["output_config"]["effort"] == "high" and "must-not-be-used" not in json.dumps(headers)
        offered = [t["name"] for t in body["tools"] if not t.get("defer_loading")]
        assert offered == ["mcp__factory__read_file"]
        assert "You are the plan review." in json.dumps(body["system"])
        assert any(b["type"] == "image" for b in body["messages"][0]["content"])

        # WHEN the result follows in the next call, THEN it reaches the model and the answer is text
        server.blocks = [{"type": "text", "text": "Done."}]
        history = [*MESSAGES, message, {"role": "tool", "tool_call_id": "toolu_1", "content": "plan-content"}]
        result = providers.chat_completion(PROVIDER, {"messages": history, "tools": TOOLS})
        assert result["choices"][0]["message"] == {"role": "assistant", "content": "Done."}
        assert "plan-content" in json.dumps(server.requests[-1][1]["messages"])


@needs_cli
@pytest.mark.parametrize(
    "status,error,expected",
    [
        (401, "authentication_error", "sign in to Claude Code again"),
        (429, "rate_limit_error", "usage limit"),
        (404, "not_found_error", "not available with your Claude plan"),
    ],
)
def test_known_causes_are_named_without_raw_messages(tmp_path, monkeypatch, status, error, expected):
    with boundary(tmp_path, monkeypatch) as server:
        server.status, server.error = status, error
        with pytest.raises(ValueError, match=expected) as caught:
            providers.chat_completion(PROVIDER, {"messages": MESSAGES})
        assert "private-detail" not in str(caught.value)


@needs_cli
def test_signed_out_cli_offers_the_sign_in_command(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-count-as-sign-in")
    value = next(c for c in connections.discover() if c["id"] == "claude-code")
    assert not value["available"] and value["command"].endswith("claude auth login")
    assert f"CLAUDE_CONFIG_DIR={tmp_path / 'claude'}" in value["command"]
    assert (tmp_path / "claude").stat().st_mode & 0o777 == 0o700
    with pytest.raises(ValueError, match="sign in"):
        connections.models(PROVIDER)


def test_signed_in_cli_is_a_selectable_connection(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(claude_client.shutil, "which", lambda name: name if name == "claude" else None)
    monkeypatch.setattr(claude_client, "account", lambda: {"loggedIn": True, "subscriptionType": "max", "email": "private@example.invalid"})
    value = next(c for c in connections.discover() if c["id"] == "claude-code")
    assert value["available"] and value["detail"] == "Signed in · Claude Max" and "private@" not in json.dumps(value)
    efforts = {}
    models = connections.models(connections.resolve("claude-code"), efforts=efforts)
    assert "claude-sonnet-5-5" in models
    assert set(efforts) == set(models) and set(efforts["claude-sonnet-5-5"]) <= set(model_registry.EFFORTS)
    (tmp_path / "claude").mkdir(exist_ok=True)
    tokens = {"accessToken": "synthetic-access", "refreshToken": "synthetic-refresh"}
    (tmp_path / "claude/.credentials.json").write_text(json.dumps({"claudeAiOauth": tokens}))
    assert {"synthetic-access", "synthetic-refresh"} <= set(browser_login.secret_values())


def test_undeclared_tools_and_unfinished_turns_are_rejected():
    def stream(*blocks, subtype="success"):
        message = {"type": "assistant", "message": {"model": "m", "content": list(blocks)}}
        return "\n".join(map(json.dumps, [message, {"type": "result", "subtype": subtype, "usage": {}}]))

    tools = {"read_file": {}}
    for name in ("Bash", "read_file", "mcp__other__read_file", "mcp__factory__write_file"):
        with pytest.raises(ValueError, match="not been approved"):
            claude_client.response(stream(call(1, "x", name)), tools)
    text = {"type": "text", "text": "Partial"}
    with pytest.raises(ValueError, match="could not complete"):
        claude_client.response(stream(text, subtype="error_during_execution"), tools)
    with pytest.raises(ValueError, match="could not complete"):
        claude_client.response(stream(text).splitlines()[0], tools)


@needs_cli
def test_gated_undeclared_call_returns_only_a_non_executable_name(tmp_path, monkeypatch):
    # GIVEN an actual Claude CLI attached to the local synthetic endpoint
    with boundary(tmp_path, monkeypatch) as server:
        server.blocks = [call(1, "private-argument", "Bash")]
        # WHEN the model asks for a built-in that the station never declared
        result = providers.chat_completion({**PROVIDER, "_tool_gate": True},
                                           {"messages": MESSAGES, "tools": TOOLS})
        # THEN the worker can display a denial and ask for guidance without exposing the payload
        tool = result["choices"][0]["message"]["tool_calls"][0]["function"]
        assert tool["name"] == "unavailable"
        assert json.loads(tool["arguments"]) == {"tool": "Bash"}
        assert "private-argument" not in json.dumps(result)
