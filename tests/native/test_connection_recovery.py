"""A dropped model connection must not end a station. Uses the real Codex client over its process boundary."""

import json
import shlex
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from windmill_factory import browser_login, budgets, codex_client, core, execution, recovery, sessions, spending

BOUNDARY = Path(__file__).resolve().parents[1] / "codex_boundary.py"
ACCOUNT = "a" * 32
SECONDS = 60


@pytest.fixture
def order(tmp_path, monkeypatch):
    """One station of an order, connected to the Codex process fixture."""
    binary = tmp_path / "bin" / "codex"
    binary.parent.mkdir()
    binary.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(BOUNDARY))}\n")
    binary.chmod(0o755)
    control = tmp_path / "control.json"
    monkeypatch.setattr(core, "DATA", tmp_path)
    monkeypatch.setattr(core, "get", lambda *_: {})
    monkeypatch.setattr(browser_login, "read", lambda _: {"auth_type": "codex"})
    monkeypatch.setattr(recovery, "CONNECTION_WAITS", (0.01, 0.01), raising=False)
    monkeypatch.setenv("FACTORY_DATA", str(tmp_path))
    monkeypatch.setenv("FACTORY_CODEX_FIXTURE", str(control))
    monkeypatch.setenv("PATH", f"{binary.parent}:/usr/bin:/bin")
    home = tmp_path / "codex" / ACCOUNT
    home.mkdir(parents=True)
    (home / "auth.json").write_text(json.dumps({"email": "test@example.invalid"}))
    provider = {"protocol": "codex", "model": "fixture-one", "oauth_id": ACCOUNT,
                "base_url": codex_client.RESOURCE}
    run = {
        "id": "order", "stage": "specify", "history": [], "project_id": "p", "provider": provider,
        "flow": {"limits": {"step_seconds": SECONDS}, "stations": {"specify": {}}},
    }

    def ask(**state):
        control.write_text(json.dumps(state))
        return sessions.request({"id": "step", "stage": "specify"}, run, {
            "messages": [{"role": "user", "content": "Plan"}],
        })

    def calls():
        found = [json.loads(p.read_text()) for p in (tmp_path / "jobs/step/usage").glob("*.json")]
        return sorted(found, key=lambda c: c["started"])

    ask.run = run
    return ask, calls


def test_dropped_connections_are_repeated_and_every_call_is_recorded(order):
    ask, calls = order
    response = ask(disconnects=2)
    assert response["choices"][0]["message"]["content"] == "OK"
    assert [c["state"] for c in calls()] == ["failed", "failed", "done"]
    assert [c.get("failure") for c in calls()] == ["connection", "connection", None]
    assert [c.get("retry_reason") for c in calls()] == [None, "connection", "connection"]
    assert calls()[0]["failure_kind"] == "responseStreamConnectionFailed"


@pytest.mark.parametrize("info,kind", [
    ("internalServerError", "internalServerError"),
    ({"responseTooManyFailedAttempts": {"httpStatusCode": 503}}, "responseTooManyFailedAttempts 503"),
])
def test_server_failures_are_repeated(order, info, kind):
    ask, calls = order
    assert ask(disconnects=1, error_info=info)["choices"][0]["message"]["content"] == "OK"
    assert [c["state"] for c in calls()] == ["failed", "done"]
    assert calls()[0]["failure_kind"] == kind


def test_a_lasting_outage_stops_after_three_calls_with_a_clear_reason(order):
    ask, calls = order
    with pytest.raises(recovery.ConnectionLost) as lost:
        ask(disconnects=9)
    assert len(calls()) == 3
    assert execution.failure_code(lost.value) == "connection"
    assert "fixture-access-secret" not in str(lost.value)


@pytest.mark.parametrize("state,kind", [
    ({"disconnects": 1, "http_status": 401}, "responseStreamConnectionFailed 401"),
    ({"disconnects": 1, "http_status": 429}, "responseStreamConnectionFailed 429"),
    ({"disconnects": 1, "error_info": {"responseTooManyFailedAttempts": {"httpStatusCode": 429}}},
     "responseTooManyFailedAttempts 429"),
    ({"disconnects": 1, "error_info": "usageLimitExceeded"}, "usageLimitExceeded"),
    ({"disconnects": 1, "edited": True}, "responseStreamConnectionFailed"),
    ({"turn": "failed"}, "unknown"),
])
def test_answers_limits_and_started_edits_are_never_repeated(order, state, kind):
    ask, calls = order
    with pytest.raises(ValueError, match="could not complete the model response"):
        ask(**state)
    assert [(c["failure"], c["failure_kind"]) for c in calls()] == [("provider", kind)]
    assert "fixture-access-secret" not in json.dumps(calls())


def test_a_codex_that_ends_before_answering_is_started_again(order):
    ask, calls = order
    assert ask(stops=1)["choices"][0]["message"]["content"] == "OK"
    assert [(c["state"], c.get("failure_kind")) for c in calls()] == [("failed", "codexStopped"), ("done", None)]


def test_a_rejected_request_names_its_step_and_is_not_repeated(order):
    ask, calls = order
    with pytest.raises(ValueError, match="could not complete the request"):
        ask(rejected=True)
    assert [(c["failure"], c["failure_kind"]) for c in calls()] == [("provider", "rejected thread/start")]
    assert "fixture-access-secret" not in json.dumps(calls())


def test_repeats_stay_within_the_station_time(monkeypatch):
    monkeypatch.setattr(recovery, "CONNECTION_WAITS", (5, 5))
    limits = []

    def lost(seconds, _):
        limits.append(seconds)
        raise recovery.ConnectionLost("lost")

    with pytest.raises(recovery.ConnectionLost):
        recovery.reconnect(3, lost)
    assert limits == [3]


def test_a_repeat_stops_when_another_order_reaches_the_project_limit(order, monkeypatch):
    # GIVEN room for the first request WHEN another order uses the rest during the wait THEN nothing is repeated.
    ask, calls = order
    ask.run["budgets"] = {budgets.DAY: {"max_tokens": 1000}}

    def wait(_):
        spending.record({"id": "other", "project_id": "p"},
                        {"id": "other-call", "started": time.time(), "state": "done", "total": 1000})

    monkeypatch.setattr(recovery, "time", SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=wait))
    with pytest.raises(budgets.Pause):
        ask(disconnects=2)
    assert len(calls()) == 1


def test_failed_calls_without_usage_do_not_reach_a_limit(order):
    # GIVEN limits in every scope WHEN an outage ends the station THEN the calls stay visible but reach nothing.
    ask, calls = order
    ask.run["pricing"] = {"usd_per_eur": 1}
    amounts = {"max_tokens": 100, "max_cost": 1}
    limits = {"run": amounts, "specify": amounts, budgets.ORDER: amounts, budgets.DAY: amounts}
    ask.run["budgets"] = {budgets.ORDER: amounts, budgets.DAY: amounts}
    with pytest.raises(recovery.ConnectionLost):
        ask(disconnects=9)
    seen = [{**c, "stage": "specify"} for c in calls()]
    rows = budgets.progress(ask.run, seen, limits)
    assert len(rows) == 8
    assert all((r["spent"], r["unmeasured"], r["missing"], r["reached"]) == (0, 3, False, False) for r in rows)
    # A successful call without usage or price stays strict for attempt limits.
    seen.append({"stage": "specify", "state": "done"})
    assert all(r["missing"] and r["reached"] for r in budgets.progress(ask.run, seen, {"run": amounts}))
