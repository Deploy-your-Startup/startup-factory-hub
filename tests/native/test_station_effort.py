"""Station settings across real HTTP requests to local provider endpoints."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from windmill_factory import core


@pytest.mark.parametrize("protocol", ["responses", "anthropic", "openai"])
def test_effort_and_provider_default(protocol, tmp_path):
    from windmill_factory import usage

    # GIVEN a local provider that records the actual request body
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            response = {
                "/messages": {"content": [{"type": "text", "text": "OK"}]},
                "/responses": {
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}]
                },
                "/chat/completions": {"choices": [{"message": {"content": "OK"}}]},
            }[self.path]
            if len(requests) == 1:
                response["model"] = (
                    "claude-sonnet-5-5" if protocol == "anthropic" else "gpt-6.2-sol-2026-12-01"
                )
                response["usage"] = {
                    "anthropic": dict(
                        input_tokens=20,
                        cache_read_input_tokens=60,
                        cache_creation_input_tokens=8,
                        output_tokens=12,
                    ),
                    "responses": dict(
                        input_tokens=88,
                        input_tokens_details=dict(cached_tokens=60),
                        output_tokens=12,
                        output_tokens_details=dict(reasoning_tokens=4),
                    ),
                    "openai": dict(
                        prompt_tokens=88,
                        prompt_tokens_details=dict(cached_tokens=60),
                        completion_tokens=12,
                        cost=0.01,
                    ),
                }[protocol]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(response).encode())

    with ThreadingHTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            # WHEN using a specific level and then explicitly selecting the provider default
            for effort in ("medium", None):
                provider = {
                    "base_url": f"http://127.0.0.1:{server.server_port}",
                    "protocol": protocol,
                    "model": "fixture",
                    "api_key": "test-key",
                    "effort": effort,
                }
                result = usage.measure(
                    tmp_path / "jobs/a/usage",
                    provider,
                    usage.CATALOG,
                    lambda: core.model_request({"messages": [{"role": "user", "content": "OK?"}]}, provider),
                )
                assert result["choices"][0]["message"]["content"] == "OK"
        finally:
            server.shutdown()
            thread.join()

    # THEN only the first call contains provider-specific thinking controls.
    configured, default = requests
    expected = {
        "responses": {"reasoning": {"effort": "medium"}},
        "anthropic": {"thinking": {"type": "adaptive"}, "output_config": {"effort": "medium"}},
        "openai": {"reasoning_effort": "medium"},
    }[protocol]
    assert not default.keys() & expected.keys()
    assert configured == default | expected

    # THEN missing measurements stay visible and the two requests persist separately.
    report = usage.report(tmp_path, {"pricing": usage.CATALOG}, [{"id": "a", "stage": "specify"}])
    totals = report["summary"]
    assert totals["calls"] == 2 and totals["total"] == 100 and totals["total_missing"] == 1
    assert totals["api_usd"] == (0.000186 if protocol == "anthropic" else 0.000182)
    assert totals["api_eur"] == pytest.approx(totals["api_usd"] / 1.082)
    assert totals["reported_usd"] == (0.01 if protocol == "openai" else None)
    assert "test-key" not in json.dumps(report)
    # WHEN another response has no usage THEN unknown is never treated as free.
    from windmill_factory import budgets

    run = {"pricing": usage.CATALOG, "budgets": {"run": {"max_cost": 1}, "specify": {"max_tokens": 125}}}
    first = budgets.progress(run, report["calls"][:1])
    assert not first[0]["reached"] and first[1]["warning"]
    assert all(row["reached"] and row["missing"] for row in budgets.progress(run, report["calls"]))
