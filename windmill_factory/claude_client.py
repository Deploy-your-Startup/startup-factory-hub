"""Model turns through the unmodified Claude Code CLI and the owner's own sign-in.

Claude Code owns sign-in, token storage and renewal. The Factory never uses
these tokens for requests and reads them only to redact them. Every call is a single turn without built-in tools:
Claude Code only learns the declared Factory tools, denies running them and
returns the request to the existing Factory loop.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from windmill_factory import core

RESOURCE = "https://claude.ai"
PREFIX = "mcp__factory__"
# Claude Code has no model list command. The connection check verifies the chosen model.
MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2")
EFFORTS = ("low", "medium", "high", "xhigh")
INSTRUCTIONS = (
    "Continue the conversation supplied as JSON messages. Its roles, previous tool calls and "
    "tool results describe the conversation so far. Do not repeat completed tool calls. "
    "Use only the supplied Factory tools, without their prefix in text. The Factory executes them in the "
    "project and enforces approvals. A tool call ends your turn and its result follows in the next "
    "conversation. Ignore the working directory named in the environment: it is empty and not the project."
)
ERRORS = {
    "authentication_failed": "Please sign in to Claude Code again on the Factory Hub server.",
    "oauth_org_not_allowed": "This Claude organization does not allow Claude Code.",
    "billing_error": "Claude rejected the request because of billing. Please check your Claude plan.",
    "rate_limit": "The usage limit of your Claude plan is reached. Please try again later.",
    "model_not_found": "This model is not available with your Claude plan. Please choose another.",
}


def home():
    path = core.DATA / "claude"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def environment():
    # An inherited key or address would silently replace the owner's sign-in.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_", "WM_"))}
    return env | {
        "CLAUDE_CONFIG_DIR": str(home()),
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_AUTOUPDATER": "1",
        "ENABLE_TOOL_SEARCH": "false",
    }


def account():
    try:
        result = subprocess.run(
            ["claude", "auth", "status", "--json"],
            env=environment(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15,
        )
        value = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return value if isinstance(value, dict) and value.get("loggedIn") is True else None


def login_command():
    setting = "CLAUDE_CONFIG_DIR=" + str(home())
    if Path("/.dockerenv").exists():
        return f"docker exec -it -e {setting} {socket.gethostname()} claude auth login"
    return f"{setting} claude auth login"


def connection():
    if not shutil.which("claude"):
        return None
    value = {"id": "claude-code", "name": "Claude Code"}
    signed_in = account()
    if not signed_in:
        return value | {
            "detail": "Sign in with your Claude subscription through Claude Code.",
            "command": login_command(),
            "available": False,
        }
    plan = signed_in.get("subscriptionType")
    return value | {
        "detail": "Signed in" + (f" · Claude {plan.title()}" if isinstance(plan, str) and plan else ""),
        "available": True,
        "provider": {
            "name": "Claude Code",
            "base_url": RESOURCE,
            "protocol": "claude",
            "model": "",
            "api_key": "",
        },
    }


def models(efforts=None):
    if not account():
        raise ValueError(ERRORS["authentication_failed"])
    if efforts is not None:
        efforts.update({model: list(EFFORTS) for model in MODELS})
    return list(MODELS)


def secret_values():
    """Redaction only."""
    try:
        record = json.loads((core.DATA / "claude/.credentials.json").read_text())["claudeAiOauth"]
        return [record.get("accessToken"), record.get("refreshToken")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def arguments(provider, folder):
    server = {
        "command": sys.executable,
        "args": ["-I", str(Path(__file__).with_name("claude_tools.py")), str(folder / "tools.json")],
    }
    result = ["claude", "-p", "--verbose", "--input-format", "stream-json", "--output-format", "stream-json"]
    result += ["--model", provider["model"], "--system-prompt-file", str(folder / "system.txt")]
    if provider.get("effort") in EFFORTS:
        result += ["--effort", provider["effort"]]
    # No built-in tools, settings, skills, hooks or saved sessions; undeclared requests are denied.
    result += ["--tools", "", "--setting-sources", "", "--disable-slash-commands", "--no-chrome"]
    result += ["--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"factory": server}})]
    return result + ["--permission-mode", "dontAsk", "--max-turns", "1", "--no-session-persistence"]


def completion(provider, payload):
    from .providers import image_blocks

    tools = {t["function"]["name"]: t["function"] for t in payload.get("tools", [])}
    system = [m["content"] for m in payload["messages"] if m["role"] == "system"]
    history = [m for m in payload["messages"] if m["role"] != "system"]
    content = [
        {"type": "text", "text": json.dumps(history, ensure_ascii=False)},
        *image_blocks(payload.get("review_images", {}), "anthropic"),
    ]
    with tempfile.TemporaryDirectory(prefix="factory-claude-") as temporary:
        folder = Path(temporary)
        (folder / "work").mkdir()
        (folder / "system.txt").write_text("\n\n".join([*system, INSTRUCTIONS]))
        (folder / "tools.json").write_text(
            json.dumps(
                [
                    {"name": name, "description": t.get("description", ""), "inputSchema": t["parameters"]}
                    for name, t in tools.items()
                ]
            )
        )
        try:
            process = subprocess.run(
                arguments(provider, folder),
                input=json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n",
                cwd=folder / "work",
                env=environment(),
                capture_output=True,
                text=True,
                timeout=provider.get("timeout", 180),
            )
        except FileNotFoundError:
            raise ValueError("Claude Code is missing on the Factory Hub server. Please install it.") from None
        except subprocess.TimeoutExpired:
            raise ValueError("Claude Code did not respond in time. Please try again.") from None
    return response(process.stdout, tools, gated=provider.get("_tool_gate", False))


def response(output, tools, *, gated=False):
    text, calls, model, result = [], [], None, None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "result":
            result = event
        if event.get("type") != "assistant":
            continue
        if event.get("error"):
            # Raw messages can contain account details. Only known causes reach the interface.
            raise ValueError(
                ERRORS.get(event["error"], "Claude Code could not complete the request. Please try again.")
            )
        model = event["message"].get("model")
        for block in event["message"]["content"]:
            if block["type"] == "text":
                text.append(block["text"])
            elif block["type"] == "tool_use":
                name = block["name"].removeprefix(PREFIX)
                if not block["name"].startswith(PREFIX) or name not in tools:
                    if not gated:
                        raise ValueError("Claude Code requested a tool that has not been approved.")
                    from .tool_gate import unavailable
                    calls.append(unavailable(block["id"], block["name"]))
                    continue
                function = {"name": name, "arguments": json.dumps(block["input"])}
                calls.append({"id": block["id"], "type": "function", "function": function})
    finished = {"success"} | ({"error_max_turns"} if calls else set())
    if not result or result.get("subtype") not in finished or not (text or calls):
        raise ValueError("Claude Code could not complete the model response. Please try again.")
    message = {"role": "assistant", "content": "\n".join(text) or None}
    if calls:
        message["tool_calls"] = calls
    # The CLI's dollar amount is an API equivalent and not billed, so it is not reported as a cost.
    return {"usage": result.get("usage"), "model": model, "choices": [{"message": message}]}
