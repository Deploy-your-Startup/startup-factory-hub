"""Owner opt-in for one bounded continuation on the same Codex account."""

import hashlib
import re
import time

from windmill_factory import core, portfolio_storage as storage


class Capacity(ValueError):
    pass


class ResponseTimeout(ValueError):
    pass


class ConnectionLost(ValueError):
    """The model connection broke before the response had any effect."""

    kind = None


class Continue(Exception):
    pass


def snapshot(selected, order_id):
    policy = storage.read(core.DATA / "model-recovery.json") or {}
    if "orders" in policy and order_id not in policy["orders"]:
        return {}
    result = {}
    for stage, provider in selected.items():
        if provider.get("protocol") != "codex" or not provider.get("oauth_id"):
            continue
        model = provider["model"]
        option = policy.get("stations", {}).get(stage, {}).get(model)
        if option is None:
            continue
        fallback = option.get("fallback", model)
        seconds = option.get("response_seconds", 120)
        if not isinstance(fallback, str) or not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", fallback):
            raise ValueError("Invalid recovery model.")
        if type(seconds) is not int or not 30 <= seconds <= 600:
            raise ValueError("Recovery response limit must be between 30 and 600 seconds.")
        result[stage] = dict(primary=model, fallback=fallback, response_seconds=seconds)
    return result


def capacity(error):
    if not isinstance(error, dict):
        return False
    text = " ".join(str(error.get(k, "")) for k in ("message", "additionalDetails", "codexErrorInfo")).lower()
    if any(w in text for w in ("quota", "billing", "usage limit", "unauthorized", "authentication")):
        return False
    return any(
        w in text for w in ("at capacity", "serveroverloaded", "server overloaded", "model is overloaded")
    )


CONNECTION_ERRORS = {
    "httpConnectionFailed", "responseStreamConnectionFailed", "responseStreamDisconnected",
    "responseTooManyFailedAttempts",
}
CONNECTION_WAITS = (2, 8)


def error_kind(error):
    """Name the provider's typed error. Its message stays out because it can contain credentials."""
    info = error.get("codexErrorInfo") if isinstance(error, dict) else None
    status = None
    if isinstance(info, dict) and len(info) == 1:
        info, detail = next(iter(info.items()))
        status = detail.get("httpStatusCode") if isinstance(detail, dict) else None
    if not isinstance(info, str) or not re.fullmatch(r"[A-Za-z]{1,60}", info):
        return "unknown"
    return f"{info} {status}" if type(status) is int else info


class TurnFailed(ValueError):
    def __init__(self, message, error):
        super().__init__(message)
        self.kind = error_kind(error)


def connection(error):
    """Only typed transport and server failures qualify. An HTTP status in the 4xx range is an answer, not an outage."""
    info = error.get("codexErrorInfo") if isinstance(error, dict) else None
    if info == "internalServerError":
        return True
    if not isinstance(info, dict) or len(info) != 1:
        return False
    kind, detail = next(iter(info.items()))
    status = detail.get("httpStatusCode") if isinstance(detail, dict) else None
    return kind in CONNECTION_ERRORS and not (isinstance(status, int) and 400 <= status < 500)


def reconnect(seconds, call):
    """Repeat a request that was lost in transit, within the time the station already has."""
    deadline = time.monotonic() + seconds
    repeated = False
    for wait in CONNECTION_WAITS:
        try:
            return call(seconds, repeated)
        except ConnectionLost:
            if time.monotonic() + wait >= deadline:
                raise
        time.sleep(wait)
        seconds, repeated = deadline - time.monotonic(), True
    return call(seconds, repeated)


def cooldown(provider):
    key = hashlib.sha256((provider["oauth_id"] + ":" + provider["model"]).encode()).hexdigest()
    return core.DATA / "model-cooldown" / (key + ".json")


def activity(step, phase, **fields):
    storage.save(
        core.DATA / "jobs" / step["id"] / "activity.json", dict(phase=phase, since=time.time(), **fields)
    )


def view(run):
    if run["state"] == "running" and run.get("step") and run.get("stage") in run.get("recovery", {}):
        return storage.read(core.DATA / "jobs" / run["step"] / "activity.json")


def request(step, provider, policy, remaining, call):
    from windmill_factory import codex_client

    retry = step.get("recovery")
    if provider["model"] != policy["primary"] or provider.get("protocol") != "codex":
        raise ValueError("Recovery settings no longer match the selected model.")
    if retry and retry["model"] != provider["model"]:
        if not retry.get("validated"):
            efforts = {}
            model = retry["model"]
            if model not in codex_client.models(provider, efforts=efforts) or (
                provider.get("effort") and model in efforts and provider["effort"] not in efforts[model]
            ):
                raise ValueError("The recovery model is unavailable for this account or thinking level.")
            retry["validated"] = True
        provider = {**provider, "model": retry["model"]}
    model = provider["model"]
    fields = dict(model=model, resumed=bool(retry))
    cooling = not retry and (storage.read(cooldown(provider)) or {}).get("until", 0) > time.time()
    try:
        if cooling:
            raise Capacity("Model cooling down.")
        seconds = min(policy["response_seconds"], remaining())
        if seconds <= 0:
            raise ResponseTimeout("Station timeout.")
        activity(step, "model", until=time.time() + seconds, **fields)
        result = call({**provider, "timeout": seconds})
    except (Capacity, ResponseTimeout) as error:
        if isinstance(error, Capacity) and not cooling:
            storage.save(cooldown(provider), {"until": time.time() + 120})
        if retry:
            raise
        step["recovery"] = dict(
            model=policy["fallback"], reason="capacity" if isinstance(error, Capacity) else "timeout"
        )
        raise Continue() from None
    activity(step, "work", **fields)
    return result
