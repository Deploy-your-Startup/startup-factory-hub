"""Monitoring figures that decide which line improvement comes next."""

import json

from windmill_factory import core, factory_insights

FLOW = {"limits": {"rework": 3}, "stations": {
    "implement": {"label": "Build", "kind": "agent", "role": "implement"},
    "check_plan": {"label": "Check plan", "kind": "agent", "role": "plan_review"},
}}
DAY = 86400


def run(ident, **values):
    return dict(dict(id=ident, factory_id="hall", project_id="demo", state="completed", stage="implement", created=0,
                     flow=FLOW, history=[ident + "-1"], rework=0, task="Add search\nDetails"), **values)


def visit(ident, stage="implement", status="pass"):
    return dict(id=ident + "-1", run_id=ident, stage=stage, state="completed", started=0, finished=5,
                result={"status": status})


def receipt(root, step, name="call", **values):
    folder = root / "jobs" / step / "usage"
    folder.mkdir(parents=True, exist_ok=True)
    call = dict(id=name, protocol="codex", model="demo-model", state="done", started=1, seconds=2)
    (folder / (name + ".json")).write_text(json.dumps(call | values))


def counts(total, usd=1.0):
    return dict(input=total - 10, cached=20, output=10, reasoning=5, cache_write=0, total=total, api_usd=usd)


def test_delivered_order_includes_its_failed_attempts(tmp_path, monkeypatch):
    # GIVEN one order that stopped at the call limit and succeeded on the second attempt
    monkeypatch.setattr(core, "DATA", tmp_path)
    runs = [run("first", state="stopped", previous={"error_kind": "turn_limit"}),
            run("second", created=10, parent_run_id="first", order_id="first")]
    receipt(tmp_path, "first-1", **counts(300))
    receipt(tmp_path, "second-1", **counts(100))
    # WHEN the owner opens monitoring
    data = factory_insights.report(runs, [visit("first", status="failed"), visit("second")])
    # THEN it is one delivered order at its full cost, and not a first-try success
    assert (data["orders"], data["delivered"], data["first_try"], data["attempts"]) == (1, 1, 0, 2)
    assert data["tokens_per_delivery"] == {"mean": 400, "samples": 1}
    assert data["usage"]["tokens"] == 400 and data["stopped_usage"]["tokens"] == 300
    stop, = data["stops"]
    assert (stop["reason"], stop["label"], stop["run_id"]) == ("turn_limit", "Build", "first")
    order, = data["costly_orders"]
    assert order["title"] == "Add search" and order["run_id"] == "second"
    station, = data["stations"]
    assert (station["first_pass"], station["attempts"], station["usage"]["tokens"]) == (1, 2, 400)


def test_missing_receipts_stay_unknown_and_never_lower_the_average(tmp_path, monkeypatch):
    # GIVEN one measured order, one with a partial receipt and one without any receipt
    monkeypatch.setattr(core, "DATA", tmp_path)
    receipt(tmp_path, "full-1", **counts(200))
    receipt(tmp_path, "part-1", "known", **counts(50))
    receipt(tmp_path, "part-1", "unknown")
    data = factory_insights.report([run("full"), run("part"), run("none")],
                                   [visit("full"), visit("part"), visit("none")])
    # THEN only the complete order enters the average and the gap is visible
    assert data["tokens_per_delivery"] == {"mean": 200, "samples": 1} and data["delivered"] == 3
    assert (data["usage"]["measured"], data["usage"]["calls"], data["usage"]["tokens"]) == (2, 3, 250)
    empty = factory_insights.report([run("none")], [visit("none")])
    assert empty["usage"]["tokens"] is None and empty["usage"]["api_usd"] is None


def test_period_keeps_whole_orders():
    # GIVEN an old order retried today and an order that started today
    runs = [run("old", created=0), run("retry", order_id="old", created=40 * DAY), run("new", created=40 * DAY)]
    # THEN the recent period never shows the retry without its earlier cost
    assert [r["id"] for r in factory_insights.in_period(runs, 7, 41 * DAY)] == ["new"]
    assert factory_insights.in_period(runs, None, 41 * DAY) == runs


def test_stop_reasons_use_recorded_state_and_roles():
    reason = factory_insights.stop_reason
    assert reason(run("a", stage="check_plan", previous={"status": "revise"})) == "plan_revisions"
    assert reason(run("a", failure={"code": "timeout"}, previous={"status": "revise"})) == "timeout"
    assert reason(run("a", error="Stopped by a human.", previous={"error_kind": "turn_limit"})) == "human"
    assert reason(run("a", stage="review", rework=3, previous={"status": "revise"})) == "rework_limit"
    assert reason(run("a", stage="review", rework=1, previous={"status": "revise"})) == "other"
    assert reason({"id": "old", "stage": "feedback"}) == "other"


def test_trials_experiments_and_other_versions_stay_apart(tmp_path, monkeypatch):
    # GIVEN a changed line, an Engineer trial and a product experiment without a repository
    monkeypatch.setattr(core, "DATA", tmp_path)
    changed = FLOW | {"limits": {"rework": 2}}
    receipt(tmp_path, "trial-1", **counts(900))
    data = factory_insights.report([
        run("before", rework=1), run("after", created=9, flow=changed),
        run("trial", engineer_source="before"), run("record", flow={"storage": "records", "stations": {}}),
    ], [visit(key) for key in ("before", "after", "trial", "record")])
    # THEN trials do not distort delivery, and the newest line version comes first
    assert data["orders"] == 2 and data["usage"]["tokens"] is None
    assert data["trials"]["attempts"] == 1 and data["trials"]["usage"]["tokens"] == 900
    assert [(v["since"], v["clean"]) for v in data["versions"]] == [(9, 1), (0, 0)]


def test_recurring_findings_come_from_the_engineer_rules():
    # GIVEN two different orders that stopped at the same plan review
    stopped = [run(key, state="stopped", stage="check_plan", previous={"status": "revise"}) for key in ("a", "b")]
    data = factory_insights.report(stopped, [visit(key, "check_plan", "revise") for key in ("a", "b")])
    finding, = data["findings"]
    assert "2 planning stops across 2 orders" in finding["text"] and finding["factory_id"] == "hall"
    assert data["weeks"][0]["week"] == "1969-12-29"
