"""Device-code sign-in owned by the official Codex app-server."""

import json
import os
import re
import time
import uuid

from windmill_factory import claude_client, codex_client, core

RESOURCE = codex_client.RESOURCE
LOCK = core.LOCK
LOGIN_SECONDS = 900


def folder():
    path = core.DATA / "oauth" / "openai"
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.chmod(0o700)
    return path


def path_for(account_id):
    if not isinstance(account_id, str) or not re.fullmatch(r"[a-f0-9]{32}", account_id):
        raise ValueError("Invalid ChatGPT access.")
    return folder() / (account_id + ".json")


def read(account_id):
    try:
        return json.loads(path_for(account_id).read_text())
    except (OSError, ValueError):
        raise ValueError("ChatGPT access not found. Please sign in again.") from None


def write(account_id, value):
    path = path_for(account_id)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(value, handle)
    tmp.chmod(0o600)
    tmp.replace(path)


def public(attempt):
    value = {
        k: v
        for k, v in attempt.items()
        if k
        in (
            "id",
            "status",
            "expires_at",
            "email",
            "error",
            "provider_id",
        )
    }
    if attempt.get("provider") == "claude":
        if attempt["status"] == "waiting":
            value.update(authorization_url=attempt["authorization_url"], public_key=attempt["public_key"])
        return value
    if attempt["status"] == "waiting":
        value.update(authorization_url=attempt["authorization_url"], user_code=attempt["user_code"])
    if attempt["status"] in ("authorized", "connected"):
        value["account_id"] = attempt["account_id"]
    return value


def status(attempt_id):
    with LOCK:
        return public(require(attempt_id))


def authorized(provider):
    if not provider.get("oauth_id"):
        if provider.get("protocol") == "codex":
            raise ValueError("Please sign in with ChatGPT first.")
        return provider
    if provider.get("protocol") != "codex" or provider.get("base_url") != RESOURCE:
        raise ValueError(
            "Please reconnect this existing ChatGPT access using the device code sign-in."
        )
    if read(provider["oauth_id"]).get("auth_type") != "codex":
        raise ValueError("Please sign in again with this ChatGPT access.")
    return provider


def provider_for(account_id, model=""):
    record = read(account_id)
    return {
        "name": "ChatGPT · " + (record.get("email") or account_id[:8]),
        "protocol": "codex",
        "base_url": RESOURCE,
        "api_key": "",
        "model": model,
        "oauth_id": account_id,
        "auth_type": "codex",
        "account_email": record.get("email", ""),
    }


def models(attempt_id):
    from windmill_factory import connections

    with LOCK:
        attempt = require(attempt_id)
        if attempt["status"] not in ("authorized", "connected"):
            raise ValueError("Please complete the sign-in at OpenAI first.")
        account_id = attempt["account_id"]
    return {"models": connections.models(provider_for(account_id))}


def connect(attempt_id, model):
    from windmill_factory import model_registry

    if not model or model not in models(attempt_id)["models"]:
        raise ValueError("Please choose an available model.")
    with LOCK:
        attempt = require(attempt_id)
        account_id = attempt["account_id"]
        previous = attempt["previous_account_id"]
    value = provider_for(account_id, model)
    core.model_request({"messages": [{"role": "user", "content": "Reply with OK only."}]}, value)
    provider_id = next(
        (
            p["id"]
            for p in model_registry.all_providers().values()
            if previous and p.get("oauth_id") == previous
        ),
        None,
    )
    with LOCK:
        attempt = require(attempt_id)
        result = model_registry.save({**value, "verified": True}, provider_id=provider_id)
        attempt.update(status="connected", provider_id=result["id"])
        core.put("logins", attempt_id, attempt)
    return result


def secret_values():
    # Redaction only. Authentication, refresh and token use are owned by Codex.
    values = claude_client.secret_values()
    paths = list(folder().glob("*.json")) + list((core.DATA / "codex").glob("*/auth.json"))
    for path in paths:
        try:
            record = json.loads(path.read_text())
            for source in (record, record.get("tokens", {})):
                values.extend(
                    source.get(k) for k in ("access_token", "refresh_token", "id_token", "OPENAI_API_KEY")
                )
        except (OSError, ValueError, TypeError, AttributeError):
            pass
    return [v for v in values if isinstance(v, str) and v]


def require(attempt_id):
    attempt = core.get("logins", attempt_id)
    if not attempt or attempt["expires_at"] < time.time():
        raise ValueError("The sign-in has expired. Please start again.")
    return attempt


def start(account_id=None, provider="codex"):
    from windmill_factory import store

    if provider == "claude" and account_id:
        raise ValueError("Invalid Claude Code login.")
    if account_id:
        read(account_id)
    with LOCK:
        active = [
            a
            for a in core.all_items("logins")
            if a["status"] in {"starting", "waiting", "verifying"} and a["expires_at"] > time.time()
        ]
        if provider == "claude" and any(a.get("provider") == "claude" for a in active):
            raise ValueError("A Claude sign-in is already open. Finish or cancel it first.")
        if len(active) >= 3:
            raise ValueError("Please complete or cancel an open sign-in first.")
        attempt = {
            "provider": provider,
            "id": uuid.uuid4().hex,
            "account_id": uuid.uuid4().hex,
            "previous_account_id": account_id,
            "status": "starting",
            "expires_at": time.time() + LOGIN_SECONDS,
            "job_id": str(uuid.uuid4()),
        }
        core.put("logins", attempt["id"], attempt)
        # A newly installed worker tag may be rejected while Windmill reloads its settings.
        # Only retry explicit rejections, always using the same job ID.
        for retry in range(16):
            try:
                store.request(
                    "POST",
                    store.api("/jobs/run/p/f/factory/device_login_wait?job_id=" + attempt["job_id"]),
                    {"payload": json.dumps({"attempt_id": attempt["id"]})},
                )
                break
            except Exception as error:
                if retry < 15 and str(error).startswith("Windmill HTTP 400:"):
                    time.sleep(1)
                    continue
                attempt.update(status="failed", error="Could not start sign-in. Please try again.")
                core.put("logins", attempt["id"], attempt)
                raise ValueError(attempt["error"]) from None
    return public(attempt)


def cancel(attempt_id):
    from windmill_factory import store

    with LOCK:
        attempt = require(attempt_id)
        if attempt["status"] in {"starting", "waiting"}:
            store.request(
                "POST",
                store.api("/jobs_u/queue/cancel/" + attempt["job_id"]),
                {"reason": "Sign-in cancelled"},
            )
            attempt.pop("authorization_url", None)
            attempt["status"] = "cancelled"
            core.put("logins", attempt_id, attempt)
        return public(attempt)


def shutdown():
    pass
