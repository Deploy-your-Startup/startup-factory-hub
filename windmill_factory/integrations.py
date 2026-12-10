"""Workspace integration credentials; no message delivery is enabled here."""

import httpx
from windmill_factory import core


def slack_public():
    value = core.get("settings", "slack") or {}
    return {
        "connected": bool(value.get("token")),
        "team": value.get("team", ""),
        "channel": value.get("channel", ""),
        "verified": bool(value.get("verified")),
    }


def connect_slack(token, channel):
    token = token.strip() or (core.get("settings", "slack") or {}).get("token", "")
    if not token:
        raise ValueError("Bitte einen Slack-Bot-Token angeben.")
    try:
        response = httpx.post(
            "https://slack.com/api/auth.test", headers={"Authorization": "Bearer " + token}, timeout=15
        )
        response.raise_for_status()
        identity = response.json()
        if not identity.get("ok"):
            raise ValueError("Slack konnte den Zugang nicht bestätigen. Bitte den Bot-Token prüfen.")
    except (httpx.HTTPError, TypeError):
        raise ValueError("Slack ist nicht erreichbar. Der bisherige Zugang bleibt erhalten.") from None
    core.put(
        "settings",
        "slack",
        {"token": token, "channel": channel.strip(), "team": identity.get("team", ""), "verified": True},
    )
    return slack_public()
