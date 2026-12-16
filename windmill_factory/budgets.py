"""Per-attempt ceilings. The native graph serializes calls within one run."""

from decimal import Decimal

from windmill_factory import core, usage


class Pause(Exception):
    """Suspend before consuming the paid response or sending another request."""


def validate(value):
    if not isinstance(value, dict) or set(value) - {
        "max_cost",
        "max_tokens",
        "warn_at_percent",
        "currency",
        "on_exceeded",
    }:
        raise ValueError("Unknown budget setting.")
    for key in ("max_tokens", "warn_at_percent"):
        maximum = 100 if key == "warn_at_percent" else 10**12
        if key in value and (type(value[key]) is not int or not 1 <= value[key] <= maximum):
            raise ValueError(f"{key} must be a whole number between 1 and {maximum} sein.")
    cost = value.get("max_cost", 1)
    if type(cost) not in (int, float) or not 0 < cost <= 10**9:
        raise ValueError("The cost limit must be a positive amount in euros.")
    if value.get("currency", "EUR") != "EUR" or value.get("on_exceeded", "pause") != "pause":
        raise ValueError("Budgets use EUR and pause when the limit is reached.")
    return value


def configured(flow, overrides=None):
    defaults = {"run": flow["limits"].get("budget", {})}
    defaults.update({key: s.get("budget", {}) for key, s in flow["stations"].items() if s["kind"] == "agent"})
    if overrides is not None:
        if not isinstance(overrides, dict) or set(overrides) - defaults.keys():
            raise ValueError("Specify budgets only for the run and active AI stations.")
        for key, patch in overrides.items():
            defaults[key] = defaults[key] | validate(patch)
    return {k: v for k, v in defaults.items() if "max_tokens" in v or "max_cost" in v}


def progress(run, calls, limits=None):
    rows = []
    for scope, budget in (run.get("budgets", {}) if limits is None else limits).items():
        selected = [
            c for c in calls if c.get("state") != "pending" and (scope == "run" or c["stage"] == scope)
        ]
        for key in ("max_tokens", "max_cost"):
            if key not in budget:
                continue
            if key == "max_tokens":
                values = [c.get("total") for c in selected]
                divisor = Decimal(1)
            else:
                values = [c.get("api_usd", c.get("reported_usd")) for c in selected]
                divisor = Decimal(str(run["pricing"]["usd_per_eur"]))
            total = sum((Decimal(str(n)) for n in values if n is not None), Decimal(0))
            cap = Decimal(str(budget[key])) * divisor
            missing = any(v is None for v in values)
            rows.append(
                dict(
                    scope=scope,
                    key=key,
                    limit=budget[key],
                    spent=float(total / divisor),
                    missing=missing,
                    reached=missing or total >= cap,
                    warning=total * 100 >= cap * budget.get("warn_at_percent", 80),
                )
            )
    return rows


def blocked(run, limits=None):
    steps = [core.get("steps", key) for key in run["history"]]
    report = usage.report(core.DATA, run, steps)
    return [row for row in progress(run, report["calls"], limits) if row["reached"]]


def check(run):
    if run.get("budgets") and blocked(run):
        raise Pause()


def extend(run, changes):
    """Require a fresh, explicit decision for every binding ceiling."""
    if not isinstance(changes, dict):
        raise ValueError("Please enter the new limits.")
    limits = {k: v.copy() for k, v in run["budgets"].items()}
    required = blocked(run)
    if set(changes) != {r["scope"] for r in required}:
        raise ValueError("All limits that were reached must be adjusted.")
    for scope, patch in changes.items():
        fields = {r["key"] for r in required if r["scope"] == scope}
        if not isinstance(patch, dict) or set(patch) != fields:
            raise ValueError("Only limits that were reached can be changed.")
        for key, value in patch.items():
            if value is None and any(
                r["scope"] == scope and r["key"] == key and r["missing"] for r in required
            ):
                del limits[scope][key]
            else:
                limits[scope][key] = value
        validate(limits[scope])
    if not required or blocked(run, limits):
        raise ValueError("The new limits must be higher than the usage so far.")
    return limits
