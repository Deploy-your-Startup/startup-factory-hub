"""Weekly usage of a ChatGPT account, read from Codex without a model call."""

import json
import os
import time

WEEK_MINUTES = 7 * 24 * 60
INTERVAL = 300


def path_for(provider):
    if provider.get("protocol") != "codex" or not provider.get("oauth_id"):
        return None
    from windmill_factory import codex_client

    try:
        return codex_client.home_for(provider["oauth_id"]) / "weekly-limit.json"
    except ValueError:
        # The model call itself reports an invalid access.
        return None


def saved(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def weekly(result):
    """Find the weekly window by its length. Plans differ in which slot holds it."""
    limits = result.get("rateLimits") or {}
    if limits.get("limitId") not in (None, "codex"):
        limits = (result.get("rateLimitsByLimitId") or {}).get("codex") or {}
    for slot in ("primary", "secondary"):
        window = limits.get(slot) or {}
        percent, resets = window.get("usedPercent"), window.get("resetsAt")
        if window.get("windowDurationMins") == WEEK_MINUTES and all(type(n) in (int, float) for n in (percent, resets)):
            return {"percent": percent, "resets_at": resets}
    return {}


def refresh(provider):
    """Read the account limits at most every five minutes. A failed read keeps the last value."""
    path = path_for(provider)
    if path is None:
        return
    current = saved(path)
    if time.time() - current.get("checked", 0) < INTERVAL:
        return
    from windmill_factory import codex_client

    try:
        with codex_client.Client(provider["oauth_id"]) as client:
            current = weekly(client.request("account/rateLimits/read"))
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError):
        pass
    temporary = path.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps({**current, "checked": time.time()}))
    os.replace(temporary, path)


def used(provider):
    """Percent of the current week, or None if Codex reported none or the week has ended."""
    path = path_for(provider)
    value = saved(path) if path else {}
    return value["percent"] if value.get("resets_at", 0) > time.time() else None
