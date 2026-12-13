"""Measured statistics; missing historical evidence is excluded, never replaced with zero."""

import math
from collections import Counter, defaultdict


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def elapsed(start, end):
    return end - start if number(start) and number(end) and end >= start else None


def metric(values):
    values = [v for v in values if number(v)]
    return {"mean": sum(values) / len(values) if values else None, "samples": len(values)}


def human_count(run, steps):
    if run.get("metrics_version") == 1:
        return len(run.get("human_events", []))
    replies = [
        m
        for m in run.get("messages", [])
        if m.get("role") == "user" and not m.get("inherited_from") and number(m.get("time"))
    ]
    decisions = [
        m
        for m in run.get("messages", [])
        if m.get("station") == "approval" and m.get("digest") and number(m.get("time"))
    ]
    questions = sum((s.get("result") or {}).get("status") == "questions" for s in steps)
    if questions > len(replies) or not decisions:
        return None
    return len(replies) + len(decisions)


def root_order(run, by_id):
    seen = set()
    while not run.get("order_id") and run.get("parent_run_id") in by_id and run["id"] not in seen:
        seen.add(run["id"])
        run = by_id[run["parent_run_id"]]
    return run.get("order_id", run["id"])


def summarize(runs, steps, labels):
    by_id = {r["id"]: r for r in runs}
    groups = defaultdict(list)
    for step in steps:
        if step["run_id"] in by_id:
            groups[step["run_id"]].append(step)
    counts = Counter(r["state"] for r in runs)
    successful = [r for r in runs if r["state"] == "completed"]
    lead_times, interventions, waits = [], [], []
    for run in successful:
        visits = groups[run["id"]]
        results = [
            s
            for s in visits
            if s["stage"] == "result"
            and (s.get("result") or {}).get("status") == "pass"
            and number(s.get("finished"))
        ]
        end = max((s["finished"] for s in results), default=None)
        lead_times.append(elapsed(run.get("created"), end))
        interventions.append(human_count(run, visits))
        waits.append(run.get("human_wait_seconds") if run.get("metrics_version") == 1 else None)
    # A project's pinned stations can differ from today's line. Extend only this
    # selection so the portfolio summary cannot add rows to an unrelated hall.
    labels = labels.copy()
    for run in runs:
        for key, station in (run.get("flow") or {}).get("stations", {}).items():
            labels.setdefault(key, station.get("label") or key)
    stages = []
    for stage, label in labels.items():
        visits = [s for group in groups.values() for s in group if s["stage"] == stage]
        stages.append(
            {
                "id": stage,
                "label": label,
                "visits": len(visits),
                "duration": metric([elapsed(s.get("started"), s.get("finished")) for s in visits]),
                "queue": metric([elapsed(s.get("created"), s.get("started")) for s in visits]),
                "failures": sum(
                    s.get("state") == "failed" or (s.get("result") or {}).get("status") == "failed"
                    for s in visits
                ),
                "revisions": sum((s.get("result") or {}).get("status") == "revise" for s in visits),
            }
        )
    closed = counts["completed"] + counts["stopped"]
    return {
        "orders": len({root_order(r, by_id) for r in runs}),
        "attempts": len(runs),
        "completed": counts["completed"],
        "stopped": counts["stopped"],
        "working": counts["queued"] + counts["running"],
        "waiting": counts["needs_input"] + counts["awaiting_approval"] + counts["budget_paused"],
        "success_rate": counts["completed"] / closed if closed else None,
        "lead_time": metric(lead_times),
        "human_interventions": metric(interventions),
        "human_wait": metric(waits),
        "processes": stages,
    }


def report(factory_id=None):
    from windmill_factory import core, factories, factory_config
    import yaml

    if factory_id:
        factories.require(factory_id)
    all_factories = core.all_items("factories")
    runs = core.all_items("runs")
    steps = core.all_items("steps")
    chosen = [f for f in all_factories if not factory_id or f["id"] == factory_id]
    ids = {f["id"] for f in chosen}
    selected_runs = [r for r in runs if factories.for_run(r) in ids]
    flow = yaml.safe_load(factory_config.read(factory_id)["content"])
    labels = {key: value["label"] for key, value in flow["stations"].items()}
    return {
        "factory_id": factory_id,
        "summary": summarize(selected_runs, steps, labels),
        "factories": [
            {
                "id": f["id"],
                "name": f["name"],
                **summarize([r for r in runs if factories.for_run(r) == f["id"]], steps, labels),
            }
            for f in chosen
        ],
        "definitions": {
            "lead_time": "Auftragseingang bis zum erzeugten Ergebnisbranch, einschließlich Warteschlange und menschlicher Wartezeit. Nur erfolgreiche Versuche.",
            "process": "Ausführungsdauer abgeschlossener Stationsbesuche; Warteschlange und menschliche Wartezeit sind nicht enthalten.",
            "human": "Antworten, Freigaben und Änderungswünsche pro erfolgreichem Versuch. Übernommene Antworten aus früheren Versuchen zählen nicht erneut.",
            "coverage": "Fehlende historische Messwerte werden ausgelassen. n zeigt die Zahl der verfügbaren Messungen. Ein Auftrag kann mehrere Versuche haben; die Kennzahlen vergleichen Versuche.",
        },
    }
