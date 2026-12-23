"""Order, day, restart and weekly limits with real Git, stages and worker against local boundaries."""

import json
import time
import uuid
from contextlib import contextmanager

import pytest

from test_verification_evidence import Boundaries, approve_order, local_workspace, project_at
from windmill_factory import agent_session, budgets, codex_client, codex_limits, core, entry, execution, factory_config, spending


class Metered(Boundaries):
    """A model that asks one question and reports its usage."""

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return super().do_POST()
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.calls = getattr(self.server, "calls", 0) + 1
        answer = {"status": "questions", "questions": ["Which view?"], "summary": "Choose a view."}
        return self.reply({
            "choices": [{"message": {"role": "assistant", "content": json.dumps(answer)}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 10},
        })


@contextmanager
def factory(tmp_path, limits=""):
    with local_workspace(tmp_path, Metered) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo", "model": "fixture"})
        project = project_at(tmp_path / "repo")
        repo = tmp_path / "repo"
        if limits:
            path = repo / "factory.yaml"
            text = path.read_text()
            assert text.count("    limits:\n") == 1
            path.write_text(text.replace("    limits:\n", "    limits:\n" + limits))
            core.git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qam", "Limits")
        yield Orders(env, server, project)


class Orders:
    def __init__(self, env, server, project):
        self.env, self.server, self.project = env, server, project

    def start(self, **options):
        return core.start_run(self.project["id"], "Maintain search", self.project["factory_id"], **options)

    def job(self, run):
        self.env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        self.env.setenv("WM_JOB_ID", str(uuid.uuid4()))

    def work(self, run):
        self.job(run)
        return execution.execute_stage(run["id"], "specify")["status"]

    def stop(self, run):
        self.env.setenv("WM_ROOT_FLOW_JOB_ID", run["windmill_job_id"])
        execution.fail_run(run["id"], "timeout")

    def pause(self, run):
        self.job(run)
        gate = execution.prepare_gate(run["id"], "budget", "specify")["gate_job_id"]
        assert core.get("runs", run["id"])["state"] == "budget_paused"
        return gate

    def extend(self, run, gate, changes):
        decision = {"action": "extend_budget", "question_id": gate, "budgets": changes}
        execution.validate_decision(core.get("runs", run["id"]), **decision)
        self.job(run)
        execution.consume_gate(run["id"], decision, gate)

    def limits(self, run):
        rows = entry.call("run", {"run_id": run["id"]})["data"]["usage"]["limits"]
        return {(row["scope"], row["key"]): row for row in rows}


def test_defaults_apply_without_configuration(tmp_path):
    # GIVEN an existing factory.yaml without order limits WHEN an order starts THEN the defaults protect it.
    with factory(tmp_path) as orders:
        run = orders.start()
        assert run["budgets"] == {
            budgets.ORDER: {"max_tokens": 20_000_000}, budgets.DAY: {"max_tokens": 40_000_000},
            budgets.WEEK: {"max_percent": 80},
        }
        assert run["max_restarts"] == 2
        assert orders.work(run) == "questions"
        row = orders.limits(run)[budgets.ORDER, "max_tokens"]
        assert row["spent"] == 100 and not row["reached"]


def test_retry_keeps_usage_and_extension(tmp_path):
    # GIVEN 100 tokens in a failed attempt WHEN retrying THEN the order reaches its limit of 150 on the next call.
    with factory(tmp_path) as orders:
        first = orders.start(budget_overrides={budgets.ORDER: {"max_tokens": 150}})
        assert orders.work(first) == "questions"
        orders.stop(first)
        second = core.retry_run(first["id"])
        assert second["order_id"] == first["id"]
        assert orders.limits(second)[budgets.ORDER, "max_tokens"]["spent"] == 100
        assert orders.work(second) == "budget_pause"
        gate = orders.pause(second)
        # WHEN the owner approves too little THEN the pause stays. More than the usage continues the visit.
        for amount in (150, 200):
            with pytest.raises(ValueError, match="higher than the usage"):
                orders.extend(second, gate, {budgets.ORDER: {"max_tokens": amount}})
        orders.extend(second, gate, {budgets.ORDER: {"max_tokens": 250}})
        assert orders.work(second) == "questions" and orders.server.calls == 2
        # THEN a third attempt inherits the extension and still counts both earlier attempts.
        orders.stop(second)
        third = core.retry_run(second["id"])
        row = orders.limits(third)[budgets.ORDER, "max_tokens"]
        assert (row["spent"], row["limit"], row["reached"]) == (200, 250, False)
        assert orders.work(third) == "budget_pause"
        # A reached limit stops the next attempt before it pays for a call.
        orders.stop(third)
        core.allow_restart(third["id"])
        fourth = core.retry_run(third["id"])
        assert orders.work(fourth) == "budget_pause" and orders.server.calls == 3


def test_native_session_pauses_before_its_first_call(tmp_path):
    # GIVEN a station with its own agent session in an order that has already used its tokens
    starts = []

    def session(files, work, state, runner, cache, on_event, should_stop, writable):
        starts.append(json.loads(files["request.json"]))
        answer = {"status": "questions", "questions": ["Which view?"], "summary": "Choose a view."}
        return {"type": "result", "result": answer}

    with factory(tmp_path) as orders:
        orders.env.setitem(agent_session.execute.__kwdefaults__, "run_container", session)
        started = orders.start(budget_overrides={budgets.ORDER: {"max_tokens": 150}})
        run = core.get("runs", started["id"])
        run["flow"]["stations"]["specify"]["harness"] = {"type": "auto"}
        run["station_providers"]["specify"]["protocol"] = "claude"
        login = core.DATA / "claude/.credentials.json"
        login.parent.mkdir()
        login.write_text(json.dumps(
            {"claudeAiOauth": {"accessToken": "synthetic", "expiresAt": (time.time() + 7200) * 1000}}
        ))
        core.put("runs", run["id"], run)
        spending.record(run, {"id": "earlier", "started": time.time(), "total": 200, "state": "done"})
        # WHEN the station starts THEN the order asks for a budget instead of failing.
        assert orders.work(run) == "budget_pause" and not starts
        gate = orders.pause(run)
        # WHEN the owner extends the budget THEN the same visit begins its session with the full order.
        orders.extend(run, gate, {budgets.ORDER: {"max_tokens": 900_000}})
        assert orders.work(run) == "questions"
        request, = starts
        assert request["resume"] is None and "Maintain search" in request["prompt"]


def test_retry_adopts_usage_from_before_the_ledger(tmp_path):
    # GIVEN an attempt measured by an older Hub WHEN retrying THEN its calls count once.
    with factory(tmp_path) as orders:
        first = orders.start()
        orders.work(first)
        orders.stop(first)
        spending.order_file(first["id"]).unlink()
        second = core.retry_run(first["id"])
        assert orders.limits(second)[budgets.ORDER, "max_tokens"]["spent"] == 100
        orders.stop(second)
        third = core.retry_run(second["id"])
        assert orders.limits(third)[budgets.ORDER, "max_tokens"]["spent"] == 100
        assert orders.limits(third)[budgets.DAY, "max_tokens"]["spent"] == 100


def test_restart_limit_needs_a_separate_decision(tmp_path):
    with factory(tmp_path) as orders:
        run = orders.start()
        for _ in range(2):
            orders.stop(run)
            run = core.retry_run(run["id"])
        orders.stop(run)
        # GIVEN two restarts WHEN automation repeats the retry THEN every call is refused.
        for _ in range(3):
            refused = entry.call("retry_run", {"run_id": run["id"]})["error"]
            assert refused["status"] == 428 and "Only the owner" in refused["detail"]
        for value in ({}, {"owner_confirmed": False}):
            assert entry.call("allow_restart", {"run_id": run["id"], "value": value})["error"]["status"] == 400
        # An earlier attempt cannot carry the decision.
        stale = entry.call("allow_restart", {"run_id": run["parent_run_id"], "value": {"owner_confirmed": True}})
        assert stale["error"]["status"] == 409
        # WHEN the owner allows it THEN exactly one more attempt starts, even after a repeated decision.
        for _ in range(2):
            assert "data" in entry.call("allow_restart", {"run_id": run["id"], "value": {"owner_confirmed": True}})
        run = entry.call("retry_run", {"run_id": run["id"]})["data"]
        orders.stop(run)
        assert entry.call("retry_run", {"run_id": run["id"]})["error"]["status"] == 428


def test_continuation_at_the_checks_counts_like_any_restart(tmp_path):
    # GIVEN a built commit whose checks were cut off WHEN the retry resumes there THEN it keeps no fresh budget.
    with local_workspace(tmp_path) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo", "model": "fixture"})
        project = project_at(tmp_path / "repo")
        run = core.start_run(project["id"], "Maintain search", project["factory_id"],
                             budget_overrides={budgets.ORDER: {"max_restarts": 1}})
        server.mode = "pass"
        assert approve_order(run, env)("implement")["status"] == "pass"
        used = budgets.progress(core.get("runs", run["id"]), [])[0]["spent"]
        assert used > 0

        def cut_off(attempt):
            env.setenv("WM_ROOT_FLOW_JOB_ID", attempt["windmill_job_id"])
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            with interrupted_checks(env), pytest.raises(ValueError):
                execution.execute_stage(attempt["id"], "verify")
            execution.fail_run(attempt["id"], "timeout")

        cut_off(run)
        resumed = core.retry_run(run["id"])
        assert resumed["resume_verify"] and "prior_verification" not in resumed
        assert budgets.progress(core.get("runs", resumed["id"]), [])[0]["spent"] == used
        env.setenv("WM_ROOT_FLOW_JOB_ID", resumed["windmill_job_id"])
        execution.fail_run(resumed["id"], "timeout")
        assert entry.call("retry_run", {"run_id": resumed["id"]})["error"]["status"] == 428


@contextmanager
def interrupted_checks(env):
    """End the checks before they report anything, like a station time limit."""
    from windmill_factory import feature_execution

    def timeout(*_, **__):
        raise ValueError("timed out")

    with env.context() as patch:
        patch.setattr(feature_execution, "execute", timeout)
        yield


def test_restart_limit_comes_from_the_order_start(tmp_path):
    with factory(tmp_path) as orders:
        run = orders.start(budget_overrides={budgets.ORDER: {"max_restarts": 0}})
        orders.stop(run)
        assert entry.call("retry_run", {"run_id": run["id"]})["error"]["status"] == 428


def test_daily_limit_covers_new_orders(tmp_path):
    # GIVEN 200 tokens per project and day WHEN one order used 100 THEN a new order pauses at the limit.
    with factory(tmp_path, "      daily_budget: {max_tokens: 200}\n") as orders:
        assert orders.work(orders.start()) == "questions"
        with pytest.raises(ValueError, match="lower the daily"):
            orders.start(budget_overrides={budgets.DAY: {"max_tokens": 1000}})
        follow_up = orders.start()
        assert orders.work(follow_up) == "budget_pause"
        rows = orders.limits(follow_up)
        assert rows[budgets.DAY, "max_tokens"]["reached"]
        assert rows[budgets.ORDER, "max_tokens"]["spent"] == 100
        # Another order never pays for a call. An extension belongs to the order it was given for.
        gate = orders.pause(follow_up)
        orders.extend(follow_up, gate, {budgets.DAY: {"max_tokens": 500}})
        assert orders.work(follow_up) == "questions"
        assert orders.work(orders.start()) == "budget_pause" and orders.server.calls == 2


def test_daily_limit_frees_up_while_paused(tmp_path, monkeypatch):
    # GIVEN a pause WHEN the last 24 hours no longer reach the limit THEN the owner continues without a change.
    with factory(tmp_path, "      daily_budget: {max_tokens: 100}\n") as orders:
        run = orders.start()
        assert orders.work(run) == "budget_pause"
        gate = orders.pause(run)
        now = time.time()
        monkeypatch.setattr(spending.time, "time", lambda: now + spending.WINDOW + 60)
        assert spending.day(run) == []
        orders.extend(run, gate, {})
        assert core.get("runs", run["id"])["state"] == "running"


def test_ledger_counts_unfinished_and_unmeasured_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    run = {"id": "order", "order_id": "order", "project_id": "project", "pricing": {"usd_per_eur": 1}}
    call = {"id": "one", "started": time.time()}
    spending.record(run, {**call, "state": "pending"})
    limits = {budgets.ORDER: {"max_tokens": 60_001, "max_cost": 1}}
    tokens, cost = budgets.progress(run, [], limits)
    assert tokens["spent"] == 60_000 and cost["spent"] == 0.06 and not tokens["missing"]
    spending.record(run, {**call, "state": "done", "total": 10, "api_usd": 0.5})
    spending.record(run, {**call, "id": "two", "state": "failed", "failure": "capacity"})
    assert budgets.progress(run, [], limits)[0]["unmeasured"] == 1
    with spending.order_file("order").open("a") as handle:
        handle.write('{"id": "cut')
    spending.record(run, {**call, "id": "three", "state": "done", "total": 5, "api_usd": 0.25})
    tokens, cost = budgets.progress(run, [], limits)
    assert tokens["spent"] == 15 and cost["spent"] == 0.75
    # A cost limit cannot be judged for a model without a price.
    spending.record(run, {**call, "id": "four", "state": "done", "total": 5})
    assert budgets.progress(run, [], limits)[1]["missing"]


def flow(**limits):
    return {"limits": limits, "stations": {}}


def test_shared_limits_resolution():
    # Defaults never undercut a larger attempt budget that was already configured.
    scopes, restarts = budgets.shared(flow(budget={"max_tokens": 30_000_000}))
    assert scopes[budgets.ORDER]["max_tokens"] == 30_000_000 and scopes[budgets.DAY]["max_tokens"] == 60_000_000
    scopes, restarts = budgets.shared(
        flow(order_budget={"max_tokens": None, "max_cost": 5, "max_restarts": 4}, daily_budget={"max_tokens": 7}),
        {budgets.ORDER: {"max_cost": 3}, budgets.DAY: {"max_tokens": 6}}, {budgets.ORDER: {"max_cost": 9}},
    )
    assert scopes[budgets.ORDER] == {"max_cost": 9} and scopes[budgets.DAY] == {"max_tokens": 6} and restarts == 4
    # An order start cannot remove a limit or change the account threshold.
    for bad in ({budgets.ORDER: {"max_tokens": None}}, {budgets.WEEK: {"max_percent": 100}},
                {budgets.ORDER: {"max_restarts": 11}}, {budgets.ORDER: 5}):
        with pytest.raises(ValueError):
            budgets.shared(flow(), bad)


@pytest.mark.parametrize("bad", [
    {"order_budget": 5}, {"order_budget": {"max_restarts": -1}}, {"order_budget": {"other": 1}},
    {"daily_budget": {"max_restarts": 1}}, {"daily_budget": {"max_tokens": 0}},
    {"codex_weekly_percent": 0}, {"codex_weekly_percent": 101}, {"codex_weekly_percent": None},
])
def test_invalid_shared_limits(bad):
    value = factory_config.parse(core.CONFIG_PATH.read_text())
    factory_config.validate_flow(value)
    value["limits"].update(bad)
    with pytest.raises(ValueError):
        factory_config.validate_flow(value)


def reading(percent, *, slot="primary", minutes=10080, resets=None):
    window = {"usedPercent": percent, "windowDurationMins": minutes, "resetsAt": resets or time.time() + 3600}
    return {"rateLimits": {"limitId": "codex", "primary": None, "secondary": None, slot: window}}


def test_weekly_window_is_found_by_length():
    assert codex_limits.weekly(reading(81, slot="secondary"))["percent"] == 81
    assert codex_limits.weekly(reading(81, minutes=300)) == {}
    assert codex_limits.weekly({"rateLimits": None}) == {}


def test_codex_week_pauses_before_the_call(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    answers, reads = [reading(79), reading(80), ValueError("offline")], []

    class Client:
        def __init__(self, account):
            assert account == "a" * 32

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def request(self, method):
            assert method == "account/rateLimits/read"
            reads.append(method)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    monkeypatch.setattr(codex_client, "Client", Client)
    account = {"protocol": "codex", "oauth_id": "a" * 32}
    run = {"id": "r", "order_id": "r", "project_id": "p", "stage": "build", "history": [], "provider": account,
           "budgets": {budgets.WEEK: {"max_percent": 80}}}
    # GIVEN 79 percent WHEN calls follow closely THEN Codex is asked once and work continues.
    budgets.check(run)
    budgets.check(run)
    assert len(reads) == 1
    path = codex_limits.path_for(account)

    def expire():
        path.write_text(json.dumps({**json.loads(path.read_text()), "checked": 0}))

    # WHEN the threshold is reached THEN work pauses, also while Codex cannot be read.
    for _ in range(2):
        expire()
        with pytest.raises(budgets.Pause):
            budgets.check(run)
    with pytest.raises(ValueError, match="higher"):
        budgets.extend(run, {budgets.WEEK: {"max_percent": 80}})
    assert budgets.extend(run, {budgets.WEEK: {"max_percent": 90}})[budgets.WEEK] == {"max_percent": 90}
    # WHEN the week resets THEN the old reading no longer counts.
    path.write_text(json.dumps({"percent": 99, "resets_at": time.time() - 1, "checked": time.time()}))
    budgets.check(run)
    # Other providers have no weekly limit.
    budgets.check({**run, "provider": {"protocol": "openai"}})
