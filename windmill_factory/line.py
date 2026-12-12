"""Build the supported native station graph from the same choices the designer presents."""

from copy import deepcopy

DEFAULTS = {"plan_review": True, "split_build": False, "review": True, "second_review": False}
OPTIONAL = {"plan_review", "frontend", "review", "second_review"}
RETRY_OUTCOMES = {"plan_review": "revise", "review": "revise", "second_review": "revise", "verify": "failed"}


def choices(changes):
    if not isinstance(changes, dict) or set(changes) - DEFAULTS.keys():
        raise ValueError("Unbekannte Linienoption. Die menschliche Freigabe und Prüfung sind Pflicht.")
    if any(type(value) is not bool for value in changes.values()):
        raise ValueError("Linienoptionen müssen true oder false sein.")
    result = DEFAULTS | changes
    if not (result["review"] or result["second_review"]):
        raise ValueError("Mindestens ein unabhängiges Code-Review ist erforderlich.")
    return result


def topology(template, options):
    """Derive both the canonical edges and the numbers. No user-provided job names or scripts."""
    stations = deepcopy(template["stations"])
    if not options["plan_review"]:
        del stations["plan_review"]
        stations["specify"]["next"]["pass"] = "approval"
    if options["split_build"]:
        stations["frontend"] = {**deepcopy(stations["implement"]), "label": "Frontend umsetzen"}
        stations["implement"]["label"] = "Backend umsetzen"
        stations["implement"]["next"]["pass"] = "frontend"
    if options["second_review"]:
        stations["second_review"] = {**deepcopy(stations["review"]), "label": "Zweite Meinung"}
        stations["review"]["next"]["pass"] = "second_review"
    if not options["review"]:
        del stations["review"]
        stations["verify"]["next"]["pass"] = "second_review"
    order = (
        "specify",
        "plan_review",
        "approval",
        "implement",
        "frontend",
        "verify",
        "review",
        "second_review",
        "result",
        "rework",
        "stop",
        "feedback",
    )
    ordered = {}
    for key in order:
        if key in stations:
            ordered[key] = {**stations[key], "number": len(ordered) + 1}
    return ordered


def configure(base, changes, template):
    """Rewire only validated transitions. Retain station edits across disable/enable cycles."""
    options = choices(changes)
    graph = topology(template, options)
    old = topology(template, choices(base.get("line", {})))
    retained = deepcopy(base.get("inactive_stations", {}))
    for key, station in base["stations"].items():
        if key not in graph and station != old[key]:
            retained[key] = deepcopy(station)
    for key, target in graph.items():
        previous = base["stations"].get(key) or retained.pop(key, None)
        if not previous:
            continue
        for field, value in previous.items():
            if field in {"number", "kind", "next"}:
                continue
            if key == "implement" and field == "label" and value == old[key]["label"]:
                continue
            target[field] = deepcopy(value)
        outcome = RETRY_OUTCOMES.get(key)
        if outcome and previous["next"].get(outcome) == "stop":
            target["next"][outcome] = "stop"
    result = {**deepcopy(base), "line": options, "stations": graph}
    result.pop("inactive_stations", None)
    if retained:
        result["inactive_stations"] = retained
    return result
