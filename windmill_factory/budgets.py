"""Ceilings per attempt, order, project day and Codex week. One run has one model call at a time."""

from decimal import Decimal

from windmill_factory import codex_limits, core, spending, usage

# Station IDs cannot contain a hyphen, so these scopes never collide with one.
ORDER, DAY, WEEK = "whole-order", "project-day", "codex-week"
SHARED = (ORDER, DAY, WEEK)
# A full implementation step used up to 5.7M tokens. An order with planning, review and
# rework fits in 20M. Two such orders fit in one day. See the README for the figures.
ORDER_TOKENS = 20_000_000
DAY_TOKENS = 40_000_000
MAX_RESTARTS = 2
WEEK_PERCENT = 80
SETTINGS = {"order_budget", "daily_budget", "codex_weekly_percent"}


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


def validate_shared(limits):
    """Check the optional limits that outlive one attempt. A null amount removes its default."""
    for key in ("order_budget", "daily_budget"):
        value = limits.get(key, {})
        if not isinstance(value, dict):
            raise ValueError(f"{key} must contain max_tokens or max_cost.")
        amounts = dict(value)
        if key == "order_budget":
            validate_restarts(amounts.pop("max_restarts", 0))
        validate({k: v for k, v in amounts.items() if v is not None or k not in ("max_tokens", "max_cost")})
    percent = limits.get("codex_weekly_percent", WEEK_PERCENT)
    if type(percent) is not int or not 1 <= percent <= 100:
        raise ValueError("codex_weekly_percent must be a whole number between 1 and 100.")


def validate_restarts(value):
    if type(value) is not int or not 0 <= value <= 10:
        raise ValueError("max_restarts must be a whole number between 0 and 10.")
    return value


def split(overrides):
    """Separate order-start values for this attempt from those for the whole order."""
    if overrides is None or not isinstance(overrides, dict):
        return overrides, {}
    return (
        {k: v for k, v in overrides.items() if k not in SHARED},
        {k: v for k, v in overrides.items() if k in SHARED},
    )


def shared(flow, overrides=None, grants=None):
    """Resolve defaults, factory.yaml, the order start and earlier owner grants, in this order."""
    limits = flow["limits"]
    attempt, overrides = split(overrides)
    run_tokens = configured(flow, attempt).get("run", {}).get("max_tokens", 0)
    order = {"max_tokens": max(ORDER_TOKENS, run_tokens), **limits.get("order_budget", {})}
    restarts = order.pop("max_restarts", MAX_RESTARTS)
    day = {"max_tokens": max(DAY_TOKENS, 2 * (order["max_tokens"] or 0)), **limits.get("daily_budget", {})}
    result = {ORDER: order, DAY: day, WEEK: {"max_percent": limits.get("codex_weekly_percent", WEEK_PERCENT)}}
    if set(overrides) - {ORDER, DAY}:
        raise ValueError("Change the Codex weekly threshold in factory.yaml.")
    for scope, patch in overrides.items():
        patch = dict(patch) if isinstance(patch, dict) else patch
        if scope == ORDER and isinstance(patch, dict) and "max_restarts" in patch:
            restarts = validate_restarts(patch.pop("max_restarts"))
        validate(patch)
        # A new order must not lift the limit that exists to contain new orders.
        if scope == DAY and any(
            day.get(key) is not None and patch[key] > day[key] for key in ("max_tokens", "max_cost") if key in patch
        ):
            raise ValueError("An order can lower the daily project limit. Raise it in factory.yaml.")
        result[scope] |= patch
    for scope, patch in (grants or {}).items():
        for key, value in patch.items():
            if result[scope].get(key) is not None:
                result[scope][key] = None if value is None else max(result[scope][key], value)
    result = {scope: {k: v for k, v in item.items() if v is not None} for scope, item in result.items()}
    return {
        scope: item for scope, item in result.items() if item.keys() & {"max_tokens", "max_cost", "max_percent"}
    }, restarts


def metered(run, station):
    """Whether calls of this station can pause for a limit."""
    limits = run.get("budgets", {})
    return any(scope in limits for scope in ("run", station, *SHARED))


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
        if scope == WEEK:
            percent = codex_limits.used(provider(run))
            if percent is not None:
                cap = budget["max_percent"]
                rows.append(dict(scope=scope, key="max_percent", limit=cap, spent=percent, missing=False,
                                 reached=percent >= cap, warning=percent * 100 >= cap * 80))
            continue
        if scope in (ORDER, DAY):
            selected = spending.order(run) if scope == ORDER else spending.day(run)
        else:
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
            # A failed call often has no usage. One dropped connection must not count as a reached limit.
            unmeasured = sum(v is None and c.get("state") == "failed" for v, c in zip(values, selected))
            missing = any(v is None and c.get("state") != "failed" for v, c in zip(values, selected))
            rows.append(
                dict(
                    scope=scope,
                    key=key,
                    limit=budget[key],
                    spent=float(total / divisor),
                    missing=missing,
                    unmeasured=unmeasured,
                    reached=missing or total >= cap,
                    warning=total * 100 >= cap * budget.get("warn_at_percent", 80),
                )
            )
    return rows


def provider(run):
    return run.get("station_providers", {}).get(run["stage"], run["provider"])


def blocked(run, limits=None):
    limits = run["budgets"] if limits is None else limits
    calls = []
    # Shared limits read their own small ledger. Load the visits for attempt limits only.
    if limits.keys() - set(SHARED):
        steps = [core.get("steps", key) for key in run["history"]]
        calls = usage.report(core.DATA, run, steps)["calls"]
    return [row for row in progress(run, calls, limits) if row["reached"]]


def check(run):
    if WEEK in run.get("budgets", {}):
        codex_limits.refresh(provider(run))
    if run.get("budgets") and blocked(run):
        raise Pause()


def extend(run, changes, *, recheck=False):
    """Require a fresh, explicit decision for every binding ceiling.

    Other orders and the passage of time also move the daily and weekly usage. A decision
    accepted a moment ago stays valid for them. The next model call pauses again if needed.
    """
    if not isinstance(changes, dict):
        raise ValueError("Please enter the new limits.")
    limits = {k: v.copy() for k, v in run["budgets"].items()}
    moving = {DAY, WEEK} & limits.keys()
    tolerated = moving if recheck else set()
    required = blocked(run)
    if set(changes) - tolerated != {r["scope"] for r in required} - tolerated:
        raise ValueError("All limits that were reached must be adjusted.")
    for scope, patch in changes.items():
        fields = {r["key"] for r in required if r["scope"] == scope}
        if not isinstance(patch, dict) or (
            set(patch) - limits[scope].keys() if scope in tolerated else set(patch) != fields
        ):
            raise ValueError("Only limits that were reached can be changed.")
        for key, value in patch.items():
            if value is None and (scope in tolerated or any(
                r["scope"] == scope and r["key"] == key and r["missing"] for r in required
            )):
                del limits[scope][key]
            else:
                limits[scope][key] = value
        if scope == WEEK:
            validate_shared({"codex_weekly_percent": limits[scope].get("max_percent")})
        else:
            validate(limits[scope])
    if (not required and not moving) or any(r["scope"] not in tolerated for r in blocked(run, limits)):
        raise ValueError("The new limits must be higher than the usage so far.")
    return limits


def grant(run, changes):
    """Keep order-wide extensions for later attempts of the same order."""
    for scope, patch in changes.items():
        if scope in SHARED:
            run.setdefault("budget_grants", {}).setdefault(scope, {}).update(patch)
