"""Contract of the Windmill/Sprowi handoff and provider event accounting."""

import importlib.util
import json
from pathlib import Path
from uuid import uuid4

import pytest

from windmill_factory import portfolio_flow, portfolio_review

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "portfolio_review_worker", ROOT / "scripts/portfolio-review-worker.py"
)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)


@pytest.mark.parametrize("project,station", [("cards", "critique"), ("garden", "inspect")])
def test_review_uses_registered_order_and_playbook_edges(project, station):
    line = {
        "entry": "check",
        "stations": {
            "check": {
                "label": "Check",
                "uses": "feature.prepare",
                "on": {"ready": {"to": station}, "failed": {"to": "halt"}},
            },
            station: {
                "label": "Review",
                "uses": "sprowi.plan-review",
                "on": {"passed": {"to": "signoff"}, "findings": {"to": "decision"}, "failed": {"to": "halt"}},
            },
            "halt": {"label": "Stop", "uses": "factory.stop"},
        },
    }
    request = {"project": project, "job": str(uuid4()), "order_key": "test", "revision": "test"}
    result = portfolio_flow.preview(line, {}, request)
    route = result["value"]["modules"][1]["value"]["branches"][0]["modules"][0]
    expression = route["value"]["input_transforms"]["payload"]["expr"]
    assert route["id"] == "plan_review"
    for value in (station, project, request["job"], "signoff", "decision", "halt"):
        assert json.dumps(value) in expression


def test_disconnected_worker_returns_failed_outcome(tmp_path):
    result = portfolio_review.review({"job": str(uuid4())}, tmp_path)
    assert result["outcome"] == "failed"
    assert not list(tmp_path.iterdir())


def test_provider_events_do_not_double_count_cached_or_reasoning_tokens(tmp_path):
    events = tmp_path / "sandbox-output/review/events.ndjson"
    events.parent.mkdir(parents=True)
    assert worker.measured_usage(tmp_path, "codex") is None
    events.write_text(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 88,
                    "cached_input_tokens": 60,
                    "output_tokens": 12,
                    "reasoning_output_tokens": 9,
                },
            }
        )
    )
    usage = worker.measured_usage(tmp_path, "codex")
    assert usage == {"input": 88, "output": 12, "total": 100, "cached": 60, "cache_write": 0}
    events.write_text(
        json.dumps(
            {
                "type": "result",
                "usage": {
                    "input_tokens": 22,
                    "cache_read_input_tokens": 60,
                    "cache_creation_input_tokens": 6,
                    "output_tokens": 12,
                },
            }
        )
    )
    usage = worker.measured_usage(tmp_path, "claude")
    assert usage == {"input": 88, "output": 12, "total": 100, "cached": 60, "cache_write": 6}


def test_credit_report(tmp_path):
    # GIVEN a Copilot session with separate cache, output and reasoning buckets
    output = tmp_path / "sandbox-output"
    output.mkdir()
    raw = dict(
        engine="copilot",
        model="gpt-5.4",
        steps=2,
        inputTokens=28,
        cachedInputTokens=60,
        outputTokens=8,
        reasoningTokens=4,
        credits=2,
        costUsd=0.02,
    )
    (output / "usage.json").write_text(json.dumps(raw))
    # WHEN assembling the receipt THEN distinguish credits from provider-reported dollars.
    receipt = {"engine": "copilot"}
    worker.review_usage(tmp_path, receipt)
    assert receipt["credits"] == 2 and receipt["usage"]["total"] == 100
    assert receipt["costs"]["api_usd"] == 0.000265
    assert receipt["costs"]["reported_usd"] is None
