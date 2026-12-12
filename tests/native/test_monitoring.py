"""Monitoring aggregates each selected run's pinned line, including retired stations."""

from windmill_factory.monitoring import summarize


def test_pinned_stations_survive_switching_lines_and_stay_scoped_to_their_hall():
    # GIVEN a split run and an older order without a snapshot in a different hall.
    current = {"implement": "Umsetzen", "review": "Review"}
    split = {
        "id": "split",
        "state": "stopped",
        "flow": {
            "stations": {
                "implement": {"label": "Backend"},
                "frontend": {"label": "UI bauen"},
                "second_review": {"label": "Zweitprüfung"},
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
    assert portfolio["implement"]["label"] == "Umsetzen"
    assert portfolio["implement"]["visits"] == 1 and hall["implement"]["visits"] == 0
    assert portfolio["frontend"] == hall["frontend"]
    assert hall["frontend"]["label"] == "UI bauen"
    assert hall["frontend"]["visits"] == 1 and hall["frontend"]["failures"] == 0
    assert hall["frontend"]["duration"] == {"mean": 4, "samples": 1}
    assert portfolio["second_review"] == hall["second_review"]
    assert hall["second_review"]["visits"] == 2
    assert hall["second_review"]["failures"] == hall["second_review"]["revisions"] == 1
    assert set(processes([legacy])) == {"implement", "review"}
