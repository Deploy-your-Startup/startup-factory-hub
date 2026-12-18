"""Station rules narrow the existing harness. They never add a tool."""

import re


_ORDER = ("allow", "ask", "deny")


def validate(rules):
    if not isinstance(rules, dict) or len(rules) > 103:
        raise ValueError("tool_policy must be a mapping of tool names to decisions.")
    for key, decision in rules.items():
        if key == "unknown":
            if decision not in ("pause", "deny"):
                raise ValueError("tool_policy.unknown must be pause or deny.")
        elif (
            not isinstance(key, str)
            or (key not in {"*", "shell"} and not re.fullmatch(r"(?:scripts|checks)\.[\w.-]+", key))
            or decision not in _ORDER
        ):
            raise ValueError("tool_policy requires shell, '*', scripts.* or checks.* with allow, ask or deny.")
    return rules


def combine(parent, child):
    """Match exact keys before '*' within a layer, then keep the stricter decision."""
    validate(parent)
    validate(child)
    merged = {}
    for key in sorted(parent.keys() | child.keys()):
        if key == "unknown":
            # No wildcard or grant may authorize an undeclared tool.
            merged[key] = "deny" if "deny" in (parent.get(key), child.get(key)) else "pause"
        else:
            decisions = [layer.get(key, layer.get("*", "allow")) for layer in (parent, child)]
            merged[key] = max(decisions, key=_ORDER.index)
    return merged


def resolve(station, key):
    """Resolve shell or a run_action ID, never a provider's raw tool name."""
    rules = station.get("tool_policy", {})
    if key == "shell":
        if "tools" in station:
            return "deny"
    elif key not in (station.get("tools") or []):
        return rules.get("unknown", "deny")
    return rules.get(key, rules.get("*", "allow"))
