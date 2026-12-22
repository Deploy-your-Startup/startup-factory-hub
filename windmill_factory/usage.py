"""One atomic record per model call. No prompts, responses or credentials."""

import json
import math
import os
import re
import time
import uuid
from decimal import Decimal

# Standard text USD / million: fresh input, cache read, 5-minute write, output.
# Sources and scope in README. Every run stores its own copy.
CATALOG = {
    "version": "2026-12-13.2",
    "fx_date": "2026-12-11",
    "usd_per_eur": 1.0820,
    "rates": {
        "gpt-6.3-astra": [8, 0.4, 10, 40],
        "gpt-6.2-astra": [8, 0.4, 10, 40],
        "gpt-6.2-sol": [2, 0.1, 2.5, 10],
        "gpt-6.1-terra": [1, 0.05, 1.25, 5],
        "gpt-6-luna": [0.1, 0.01, 0.125, 0.5],
        "gpt-5.6-luna": [0.2, 0.02, 0.25, 1.2],
        "gpt-5.6-sol": [5, 0.5, 6.25, 30],
        "gpt-5.6": [5, 0.5, 6.25, 30],
        "gpt-5.5": [5, 0.5, 6.25, 30],
        "gpt-5.4": [2.5, 0.25, 3.125, 15],
        "gpt-5.4-mini": [0.75, 0.075, 0.9375, 4.5],
        "claude-haiku-5-5": [0.1, 0.01, 0.125, 0.5],
        "openrouter/anthropic/claude-sonnet-5.5": [2, 0.1, 2.5, 10],
        "claude-sonnet-5-5": [2, 0.1, 2.5, 10],
        "claude-opus-5-5": [4, 0.2, 5, 20],
    },
}


def tokens(raw, protocol):
    if not isinstance(raw, dict):
        return {}

    def field(*keys, default=None):
        return next((raw[key] for key in keys if key in raw), default)

    inputs = field("input_tokens", "prompt_tokens", "inputTokens")
    outputs = field("output_tokens", "completion_tokens", "outputTokens")
    a = field("input_tokens_details", "prompt_tokens_details") or {}
    b = field("output_tokens_details", "completion_tokens_details") or {}
    if not isinstance(a, dict) or not isinstance(b, dict):
        return {}
    cached = field(
        "cached_input_tokens",
        "cache_read_input_tokens",
        "cachedInputTokens",
        default=a.get("cached_tokens", 0),
    )
    written = field("cache_creation_input_tokens", "cacheWriteTokens", default=0)
    reasoning = field(
        "reasoning_output_tokens",
        "reasoningOutputTokens",
        "reasoningTokens",
        default=b.get("reasoning_tokens", 0),
    )
    if not all(type(n) is int and 0 <= n < 2**53 for n in (inputs, outputs, cached, written, reasoning)):
        return {}
    if protocol in ("anthropic", "claude", "copilot", "opencode"):
        inputs += cached + written
    if protocol in ("copilot", "opencode"):
        outputs += reasoning
    if inputs < cached + written or outputs < reasoning:
        return {}
    return dict(
        input=inputs,
        output=outputs,
        cached=cached,
        cache_write=written,
        reasoning=reasoning,
        total=inputs + outputs,
    )


def price(catalog, model, counts, reported=None):
    # Providers may return the dated snapshot of the requested model.
    model = re.sub(r"-20[0-9]{2}-[0-9]{2}-[0-9]{2}$", "", model or "")
    rates = catalog["rates"].get(model)
    result = {}
    if type(reported) in (float, int) and 0 <= reported < 1e12 and math.isfinite(reported):
        result["reported_usd"] = reported
    if counts and rates and not (model == "claude-haiku-5-5" and counts["input"] > 100000):
        units = [
            counts["input"] - counts["cached"] - counts["cache_write"],
            counts["cached"],
            counts["cache_write"],
            counts["output"],
        ]
        result["api_usd"] = float(sum(n * Decimal(str(p)) for n, p in zip(units, rates)) / 1000000)
    return result


def write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data))
    os.replace(temporary, path)


def measure(directory, provider, catalog, request, *, retry=None, record=None):
    path = directory / (uuid.uuid4().hex + ".json")
    protocol = provider.get("protocol", "openai")
    entry = dict(
        id=path.stem, protocol=protocol, model=provider["model"], state="pending", started=time.time()
    )
    entry["requested_model"] = entry["model"]
    if retry:
        entry["retry_reason"] = retry
    directory.mkdir(parents=True, exist_ok=True)
    write(path, entry)
    if record:
        record(entry)
    started = time.monotonic()
    try:
        response = request()
    except Exception as error:
        from . import recovery
        reason = "provider"
        if isinstance(error, recovery.Capacity):
            reason = "capacity"
        elif isinstance(error, recovery.ConnectionLost):
            reason = "connection"
        elif isinstance(error, (TimeoutError, recovery.ResponseTimeout)):
            reason = "timeout"
        entry.update(state="failed", failure=reason)
        if kind := getattr(error, "kind", None):
            entry["failure_kind"] = kind
        raise
    else:
        # These adapters start an ephemeral thread or a non-persistent CLI per completion.
        if protocol in ("codex", "claude"):
            entry["fresh_session"] = True
        raw = response.get("usage")
        model = response.get("model")
        if isinstance(model, str) and 0 < len(model) <= 160:
            entry["model"] = entry["reported_model"] = model
        counts = tokens(raw, protocol)
        if not counts:
            entry["usage_issue"] = "missing" if raw is None else "invalid"
        reported = response.get("total_cost_usd")
        if isinstance(raw, dict):
            reported = raw.get("cost", reported)
        entry.update(state="done", **counts, **price(catalog, entry["model"], counts, reported))
        return response
    finally:
        entry.update(seconds=round(time.monotonic() - started, 3))
        write(path, entry)
        if record:
            record(entry)


def summary(calls, catalog):
    result = {"calls": len(calls)}
    for key in ("total", "reported_usd", "api_usd"):
        values = [c[key] for c in calls if key in c]
        result[key] = sum(values) if values else None
        result[key + "_missing"] = len(calls) - len(values)
        if key.endswith("_usd") and values:
            result[key[:-3] + "eur"] = sum(values) / catalog["usd_per_eur"]
    return result


def report(data, run, steps):
    catalog = run.get("pricing")
    if not catalog:
        return None
    stations = {}
    calls = []
    for step in steps:
        for path in (data / "jobs" / step["id"] / "usage").glob("*.json"):
            entry = json.loads(path.read_text())
            entry.update(step=step["id"], stage=step["stage"])
            stations.setdefault(step["stage"], []).append(entry)
            calls.append(entry)
    return dict(
        summary=summary(calls, catalog),
        calls=sorted(calls, key=lambda x: x["started"]),
        stations={k: summary(v, catalog) for k, v in stations.items()},
        pricing={k: v for k, v in catalog.items() if k != "rates"},
    )


def within_ceiling(ceiling, usages, model, engine):
    """Stop between Sprowi calls if a configured ceiling cannot be measured."""
    total = 0
    dollars = Decimal(0)
    for raw in usages:
        counts = tokens(raw, engine)
        if "max_tokens" in ceiling:
            if not counts or not counts["total"]:
                return False
            total += counts["total"]
            if total >= ceiling["max_tokens"]:
                return False
        if "max_cost" in ceiling:
            prices = price(CATALOG, model, counts, raw.get("costUsd") or None)
            cost = prices.get("api_usd", prices.get("reported_usd"))
            if not cost:
                return False
            dollars += Decimal(str(cost))
            if dollars >= Decimal(str(ceiling["max_cost"])) * Decimal(str(CATALOG["usd_per_eur"])):
                return False
    return bool(usages)


if __name__ == "__main__":
    import sys

    sys.exit(0 if within_ceiling(**json.load(sys.stdin)) else 1)
