"""Station settings across real HTTP requests to local provider endpoints."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from windmill_factory import core


@pytest.mark.parametrize("protocol", ["responses", "anthropic", "openai"])
def test_effort_and_provider_default(protocol):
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
                result = core.model_request({"messages": [{"role": "user", "content": "OK?"}]}, provider)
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
