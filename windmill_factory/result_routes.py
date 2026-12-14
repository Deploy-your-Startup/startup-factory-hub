"""Typed destinations for the release check, following the station on/to syntax."""

TARGETS = {"clean": {"complete", "stop"}, "conflict": {"integration", "stop"}, "failed": {"stop"}}


def validate(policy):
    if (
        not isinstance(policy, dict) or set(policy) != {"check", "next"}
        or policy["check"] != "git_merge" or not isinstance(policy["next"], dict)
        or set(policy["next"]) != set(TARGETS)
    ):
        raise ValueError("release_check benötigt git_merge und die Wege clean, conflict und failed.")
    for outcome, target in policy["next"].items():
        if not isinstance(target, str) or target not in TARGETS[outcome]:
            raise ValueError(f"release_check: Ungültiges Ziel für {outcome}.")
    return policy


def resolve(raw):
    if not isinstance(raw, dict) or set(raw) != {"check", "on"} or not isinstance(raw["on"], dict):
        raise ValueError("release_check benötigt check und on.")
    routes = {}
    for outcome, edge in raw["on"].items():
        if not isinstance(edge, dict) or set(edge) != {"to"}:
            raise ValueError(f"release_check: {outcome} benötigt ein Ziel.")
        routes[outcome] = edge["to"]
    return validate({"check": raw["check"], "next": routes})
