"""Strict subprocess fixture for the documented Codex JSON-RPC boundary."""

import json
import os
import sys
import threading
import time
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
control = Path(os.environ["FACTORY_CODEX_FIXTURE"])
assert home.parent == Path(os.environ["FACTORY_DATA"]) / "codex"
assert not any(k.startswith("OPENAI_") for k in os.environ)
(home / "fixture.pid").write_text(str(os.getpid()))
lock = threading.Lock()
tools = []


def send(message):
    with lock:
        print(json.dumps(message), flush=True)


def mode():
    return json.loads(control.read_text())


def finish_login():
    while True:
        state = mode()
        if state.get("login") in ("success", "failed"):
            if state["login"] == "success":
                auth = {
                    "email": state.get("email", "test@example.invalid"),
                    "tokens": {
                        "access_token": "fixture-access-secret",
                        "refresh_token": "fixture-refresh-secret",
                    },
                }
                (home / "auth.json").write_text(json.dumps(auth))
                (home / "auth.json").chmod(0o600)
            send(
                {
                    "method": "account/login/completed",
                    "params": {
                        "loginId": "fixture-login",
                        "success": state["login"] == "success",
                        "error": None if state["login"] == "success" else "fixture-access-secret",
                    },
                }
            )
            return
        time.sleep(0.01)


for line in sys.stdin:
    request = json.loads(line)
    method = request.get("method")
    if method == "initialized":
        continue
    if "error" in request:
        continue
    params = request.get("params", {})
    if method == "initialize" and mode().get("stops", 0) > 0:
        control.write_text(json.dumps({**mode(), "stops": mode()["stops"] - 1}))
        sys.exit(1)
    elif method == "initialize":
        assert params["clientInfo"]["name"] == "startup_factory"
        assert params["capabilities"]["experimentalApi"] is True
        result = {"userAgent": "fixture"}
    elif method == "account/login/start":
        assert params == {"type": "chatgptDeviceCode"}
        if mode().get("start_error"):
            send({"id": request["id"], "error": {"code": -32000, "message": "fixture-access-secret"}})
            continue
        result = {
            "type": "chatgptDeviceCode",
            "loginId": "fixture-login",
            "verificationUrl": mode().get("url", "https://auth.openai.com/codex/device"),
            "userCode": "ABCD-1234",
        }
        send({"id": request["id"], "result": result})
        threading.Thread(target=finish_login, daemon=True).start()
        continue
    elif method == "account/read":
        assert params.get("refreshToken") is False
        auth = home / "auth.json"
        result = {
            "requiresOpenaiAuth": True,
            "account": {
                "type": "chatgpt",
                "email": json.loads(auth.read_text())["email"],
                "planType": "plus",
            }
            if auth.exists()
            else None,
        }
    elif method == "account/rateLimits/read":
        window = {"usedPercent": 12, "windowDurationMins": 10080, "resetsAt": int(time.time()) + 3600}
        result = {"rateLimits": {"limitId": "codex", "primary": window, "secondary": None}}
    elif method == "model/list":
        assert params["includeHidden"] is False
        result = (
            {
                "data": [{"model": "fixture-one", "hidden": False}, {"model": "hidden", "hidden": True}],
                "nextCursor": "page2",
            }
            if not params["cursor"]
            else {"data": [{"model": "fixture-two", "hidden": False}], "nextCursor": None}
        )
    elif method == "thread/start" and mode().get("rejected"):
        send({"id": request["id"], "error": {"code": -32600, "message": "fixture-access-secret"}})
        continue
    elif method == "thread/start":
        assert params["experimentalRawEvents"]
        assert params["ephemeral"] and params["environments"] == []
        assert params["approvalPolicy"] == "never"
        model = params["model"]
        expected = mode().get("write_workspace")
        if mode().get("recovery"):
            expected = params.get("cwd")
            assert expected and Path(expected).parent.parent == control.parent / "jobs"
        assert params["sandbox"] == ("workspace-write" if expected else "read-only")
        assert params.get("cwd") == expected
        assert params["modelProvider"] == "openai"
        assert params["model"] in ("fixture-one", "fixture-two")
        tools = params["dynamicTools"]
        if mode().get("station_probe") or mode().get("recovery"):
            assert [tool["name"] for tool in tools] == ["shell"]
        elif tools:
            assert tools == [
                {
                    "type": "function",
                    "name": "inspect_factory",
                    "description": "Read",
                    "inputSchema": {"type": "object"},
                }
            ]
        result = {"thread": {"id": "fixture-thread"}, "model": model}
    elif method == "turn/start":
        assert params["threadId"] == "fixture-thread" and params["environments"] == []
        if mode().get("station_probe"):
            assert params["effort"] == "high"
        history = json.loads(params["input"][0]["text"])
        assert isinstance(history, list)
        # An unrelated notification must not complete the request or the model turn.
        send(
            {
                "method": "turn/completed",
                "params": {"threadId": "other", "turn": {"id": "other", "status": "completed"}},
            }
        )
        send({"id": request["id"], "result": {"turn": {"id": "fixture-turn"}}})
        pending_tool = tools and mode().get("station_probe") and history[-1]["role"] != "tool"
        if not pending_tool:
            send(
                {
                    "method": "thread/tokenUsage/updated",
                    "params": {
                        "threadId": "fixture-thread",
                        "turnId": "fixture-turn",
                        "tokenUsage": {
                            "total": {
                                "inputTokens": 88,
                                "cachedInputTokens": 60,
                                "outputTokens": 12,
                                "reasoningOutputTokens": 5,
                            }
                        },
                    },
                }
            )
        state = mode()
        if state.get("recovery") and model == "fixture-one":
            send({"method": "error", "params": {
                "threadId": "fixture-thread", "turnId": "fixture-turn", "willRetry": True,
                "error": {"codexErrorInfo": "serverOverloaded", "message": "fixture-access-secret"},
            }})
        elif state.get("disconnects", 0) > 0:
            control.write_text(json.dumps({**state, "disconnects": state["disconnects"] - 1}))
            if state.get("edited"):
                send({"method": "item/completed", "params": {
                    "threadId": "fixture-thread", "turnId": "fixture-turn",
                    "item": {"type": "fileChange"},
                }})
            send({"method": "turn/completed", "params": {
                "threadId": "fixture-thread",
                "turn": {"id": "fixture-turn", "status": "failed", "error": {
                    "message": "fixture-access-secret",
                    "codexErrorInfo": state.get("error_info") or {"responseStreamConnectionFailed": {
                        "httpStatusCode": state.get("http_status")}},
                }},
            }})
        elif state.get("turn") == "failed":
            send(
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "fixture-thread",
                        "turn": {
                            "id": "fixture-turn",
                            "status": "failed",
                            "error": {"message": "fixture-access-secret"},
                        },
                    },
                }
            )
        elif state.get("turn") == "crash":
            sys.exit(7)
        elif state.get("turn") == "unexpected_tool":
            send(
                {
                    "id": "server-1",
                    "method": "item/commandExecution/requestApproval",
                    "params": {"threadId": "fixture-thread", "turnId": "fixture-turn"},
                }
            )
        elif tools and not state.get("recovery") and history[-1]["role"] != "tool":
            send(
                {
                    "id": "server-1",
                    "method": "item/tool/call",
                    "params": {
                        "threadId": "fixture-thread",
                        "turnId": "fixture-turn",
                        "callId": "fixture-call",
                        "tool": "shell" if state.get("station_probe") else "inspect_factory",
                        "arguments": {
                            "command": "echo probe > probe.txt && cat probe.txt"
                            if state.get("write_workspace")
                            else "cat probe.txt"
                        }
                        if state.get("station_probe")
                        else {"factory_id": "factory-a"},
                        "namespace": None,
                    },
                }
            )
            if pending_tool:
                time.sleep(0.25)
                send({"method": "rawResponse/completed", "params": {
                    "threadId": "fixture-thread", "turnId": "fixture-turn",
                    "usage": {"inputTokens": 88, "cachedInputTokens": 60, "outputTokens": 12,
                              "reasoningOutputTokens": 5, "totalTokens": 100},
                }})
        else:
            text = "OK"
            if state.get("recovery"):
                assert model == "fixture-two"
                text = json.dumps({"status": "questions", "questions": ["Continue?"], "summary": "Recovered"})
            if history[-1]["role"] == "tool":
                assert history[-1]["tool_call_id"] == "fixture-call"
                if state.get("station_probe"):
                    assert json.loads(history[-1]["content"]) == {"exit_code": 0, "output": "probe\n"}
                    text = json.dumps({"status": "pass", "summary": "Write test checked."})
                else:
                    assert json.loads(history[-1]["content"]) == {"name": "Test Factory"}
                    text = "Test Factory is ready."
            send(
                {
                    "method": "item/completed",
                    "params": {
                        "threadId": "fixture-thread",
                        "turnId": "fixture-turn",
                        "item": {"type": "agentMessage", "text": text},
                    },
                }
            )
            send(
                {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "fixture-thread",
                        "turn": {"id": "fixture-turn", "status": "completed"},
                    },
                }
            )
        continue
    else:
        raise AssertionError("Unexpected method: " + str(method))
    send({"id": request["id"], "result": result})
