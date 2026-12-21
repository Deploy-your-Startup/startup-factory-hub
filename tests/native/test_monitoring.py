"""Monitoring aggregates each selected run's pinned line, including retired stations."""

from windmill_factory.monitoring import summarize


def test_pinned_stations_survive_switching_lines_and_stay_scoped_to_their_hall():
    # GIVEN a split run and an older order without a snapshot in a different hall.
    current = {"implement": "Implement", "review": "Review"}
    split = {
        "id": "split",
        "state": "stopped",
        "flow": {
            "stations": {
                "implement": {"label": "Backend"},
                "frontend": {"label": "Build UI"},
                "second_review": {"label": "Second check"},
            }
        },
    }
    legacy = {"id": "legacy", "state": "completed"}
    steps = [
        {"run_id": "split", "stage": "frontend", "started": 10, "finished": 14},
        {"run_id": "split", "stage": "second_review", "result": {"status": "revise"}},
        {"run_id": "split", "stage": "second_review", "state": "failed"},
        {"run_id": "legacy", "stage": "implement", "result": {"status": "pass"}},
        {"run_id": "unselected", "stage": "frontend", "state": "failed"},
    ]

    # WHEN the current line no longer has split builds or second opinions.
    def processes(runs):
        return {row["id"]: row for row in summarize(runs, steps, current)["processes"]}

    # THEN portfolio and hall totals preserve measurements without leaking into other halls.
    portfolio = processes([legacy, split])
    hall = processes([split])
    assert portfolio["implement"]["label"] == "Implement"
    assert portfolio["implement"]["visits"] == 1 and hall["implement"]["visits"] == 0
    assert portfolio["frontend"] == hall["frontend"]
    assert hall["frontend"]["label"] == "Build UI"
    assert hall["frontend"]["visits"] == 1 and hall["frontend"]["failures"] == 0
    assert hall["frontend"]["duration"] == {"mean": 4, "samples": 1}
    assert portfolio["second_review"] == hall["second_review"]
    assert hall["second_review"]["visits"] == 2
    assert hall["second_review"]["failures"] == hall["second_review"]["revisions"] == 1
    assert set(processes([legacy])) == {"implement", "review"}


def test_comparison_requires_same_order_and_terminal_times_and_follows_roles():
    from windmill_factory.monitoring import comparisons

    # GIVEN two retries, a different factory, an unrelated order and a renamed handoff
    original = dict(id="first", state="completed", created=10, factory_id="a", base_sha="sha", rework=2)
    retry = dict(original, id="second", created=100, parent_run_id="first", order_id="first", rework=0,
                 flow={"stations": {"ship": {"role": "result"}}})
    active = dict(retry, id="third", parent_run_id="second", state="running", created=200, base_sha="other")
    steps = [
        dict(run_id="first", stage="result", finished=81, result={"status": "pass"}),
        dict(run_id="second", stage="ship", finished=130, result={"status": "pass"}),
        dict(run_id="third", stage="ship", finished=201, result={"status": "pass"}),
    ]
    # WHEN metrics are derived from each attempt's own snapshot
    pairs = comparisons([original, retry, active, dict(retry, id="wrong", factory_id="b"),
                         dict(retry, id="foreign", order_id="other")], steps)
    # THEN only real consecutive attempts are paired. Incomplete work has no duration.
    current, previous = pairs
    assert (previous["before"]["duration"], previous["after"]["duration"]) == (71, 30)
    assert (previous["before"]["rework"], previous["after"]["rework"]) == (2, 0)
    assert previous["same_base"] and not current["same_base"]
    assert current["after"]["duration"] is None and current["after"]["interventions"] is None


def test_comparison_names_resume_and_preserves_unknown_metrics_and_legacy_coach_attempts():
    from windmill_factory.monitoring import comparisons

    # GIVEN a legacy factory, a pending coach predecessor, and an approved candidate
    first = dict(id="old", project_id="demo", state="awaiting_approval", metrics_version=1, base_sha="same")
    second = dict(first, id="retry", factory_id="demo", parent_run_id="old", state="completed",
                  resume_verify=True, human_events=[])
    # WHEN comparing the same Git base THEN the resumed attempt remains distinguishable
    pair, = comparisons([first, second], [])
    assert pair["same_base"]
    assert pair["before"]["entry"] == "start" and pair["after"]["entry"] == "verification"
    assert pair["before"]["interventions"] is None and pair["after"]["interventions"] == 0
    assert pair["after"]["duration"] is None


def test_completed_runs_without_delivery_use_recorded_finish_time():
    from windmill_factory.monitoring import comparisons

    # GIVEN successful attempts without a handoff station
    first = dict(id="old", factory_id="demo", state="completed", created=10, finished=70,
                 flow={"publish": {"mode": "none"}})
    retry = dict(first, id="new", parent_run_id="old", created=75, finished=120)
    # WHEN comparing durations THEN use the recorded completion, excluding invalid intervals
    pair, = comparisons([first, retry], [])
    assert [pair[side]["duration"] for side in ("before", "after")] == [60, 45]
    pair, = comparisons([first, dict(retry, finished=1)], [])
    assert pair["after"]["duration"] is None


def test_visit_diagnostics_keep_failed_tool_and_separate_historical_attempts(tmp_path):
    import json
    from windmill_factory import diagnostics, worker

    # GIVEN a legacy snapshot without a final result and a fresh visit with one remaining turn.
    old = tmp_path / "jobs" / "old"
    old.mkdir(parents=True)
    (old / "session.json").write_text(json.dumps({"events": [
        {"role": "tool_call", "text": "private"},
        {"role": "tool", "text": '{"exit_code":127,"output":"private"}'},
        {"role": "tool_call", "text": "private"},
    ]}))
    new = tmp_path / "jobs" / "new"
    config = dict(workdir=tmp_path, prompt="test", context={}, max_turns=1,
                  tool_timing=lambda *args: diagnostics.record(new, *args))
    tool = dict(name="shell", arguments=json.dumps({"command": "printf private && exit 3"}))
    # WHEN a real shell command consumes the last turn
    result = worker.execute_agent(config, lambda _: {
        "choices": [{"message": {"tool_calls": [{"id": "call", "function": tool}]}}]
    })
    run = dict(flow={"limits": {"agent_turns": 30}, "stations": {"build": {"agent_turns": 1}}})
    steps = [dict(stage="build", id=key, result=result, created=2, started=5, finished=8)
             for key in ("old", "new")]
    first, last = diagnostics.visits(tmp_path, run, steps, [{"step": "new"}])
    # THEN timings and missing results remain distinct, without forwarding text.
    assert first["tools"] == dict(source="snapshot", requests=2, results=1, nonzero=1, unavailable=1)
    assert last["reason"] == "turn_limit" and last["turns_limit"] == 1
    assert last["queue"] == last["seconds"] == 3
    event, = last["tools"]["events"]
    assert event["exit"] == 3 and event["seconds"] >= 0
    assert "private" not in json.dumps([first, last]) + (new / "tool-times.jsonl").read_text()
    diagnostics.record(new, "shell", event["started"], {"exit_code": 127}, protected=True)
    protected = diagnostics.tools(new)["events"][-1]
    assert protected["tool"] == "tool" and protected["exit"] is None
    (old / "session.json").write_text("{")
    assert diagnostics.tools(old)["source"] == "unknown"


def test_late_codex_usage_stays_bound_to_the_turn():
    import collections
    import queue
    import time
    from windmill_factory.codex_client import Client, trailing_usage

    # GIVEN asynchronous notifications from different threads and turns in the real client queue
    client = Client.__new__(Client)
    client.events = collections.deque()
    client.incoming = queue.Queue()
    for thread, turn, count in (("other", "a", 9), ("t", "other", 8), ("t", "a", 7)):
        client.incoming.put(dict(method="thread/tokenUsage/updated", params=dict(
            threadId=thread, turnId=turn, tokenUsage={"total": {"inputTokens": count}})))
    # WHEN the tool request precedes usage THEN only its own counts are returned, never invented.
    assert trailing_usage(client, "t", "a", time.monotonic()+1) == {"inputTokens": 7}
    client.incoming.put(None)
    assert trailing_usage(client, "t", "a", time.monotonic()+1) is None


def test_codex_usage_after_tool_dispatch():
    import collections
    import queue
    import threading
    import time
    from windmill_factory.codex_client import Client, trailing_usage

    # GIVEN the external server reports usage after the tool request
    client = Client.__new__(Client)
    client.events = collections.deque()
    client.incoming = queue.Queue()
    event = dict(method="thread/tokenUsage/updated", params=dict(
        threadId="t", turnId="a", tokenUsage={"total": {"inputTokens": 91}}))
    timer = threading.Timer(0.25, client.incoming.put, args=(event,))
    timer.start()
    # WHEN collecting the final receipt THEN keep it without executing a tool
    assert trailing_usage(client, "t", "a", time.monotonic()+2) == {"inputTokens": 91}
    timer.join()
