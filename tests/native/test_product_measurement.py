"""Exercise the Hub plan, the native worker and the deployed Sprowi script together."""

import json

import pytest

from windmill_factory import core, product_experiment as experiment, worker


@pytest.mark.parametrize(("sample", "events", "verdict"), [
    (2, 0, "inconclusive"),
    (10, 2, "rejected"),
    (10, 3, "supported"),
])
def test_record_measurement_never_decides_for_the_owner(tmp_path, sample, events, verdict):
    # GIVEN the same accepted plan and a new cumulative observation
    spec = experiment.Plan(
        hypothesis="A hint helps after an empty search", audience="Search users",
        distribution="Show the hint on an empty result", event="Open a result",
        source="Local counts", start="2026-01-01", end="2026-01-02", minimum=10, target=3,
    ).sprowi()
    observation = experiment.Observation(
        eventCount=events, sampleSize=sample, source="Local counts", recordedAt="2026-01-03",
    )
    (tmp_path / "input.json").write_text(json.dumps({
        "values": {"spec": spec}, "feedback": observation.model_dump_json(),
    }))
    # WHEN the worker runs the measurement without a repository or model
    action = experiment.MEASURE
    result = worker.main({
        "stage": "measure", "kind": "script", "actions": [action], "record_line": True,
        "workdir": str(tmp_path), "command_timeout": 15,
        "harness": {"actions": {action: {"argv": ["node", str(core.ROOT / "sprowi/measure-experiment.mjs")]}}},
    }, None)

    # THEN even a missed target is a successful measurement that awaits the owner
    assert result["status"] == "pass"
    graph = experiment.GRAPH
    assert graph["stations"]["measure"]["next"][result["status"]] == "choose"
    view = experiment.view(
        {"flow": graph, "record_input": {"spec": spec}},
        [{"id": "test-visit", "stage": "measure", "result": result}],
    )
    assert view["measurements"][0]["evaluation"]["verdict"] == verdict
    assert view["decision"] is None
