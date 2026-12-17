"""Owner opt-in for one bounded continuation on the same Codex account."""

import hashlib
import re
import time

from windmill_factory import core, portfolio_storage as storage


class Capacity(ValueError):
    pass


class ResponseTimeout(ValueError):
    pass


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
