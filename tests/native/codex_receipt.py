"""Run the worker's pinned Codex against one synthetic SSE response, without network access."""

import json
import os
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from windmill_factory.codex_client import turn_usage
from windmill_factory.usage import tokens


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def event(self, kind, **data):
        body = json.dumps(dict(type=kind, **data))
        self.wfile.write(f"event: {kind}\ndata: {body}\n\n".encode())
        self.wfile.flush()

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.server.requests += 1
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.event("response.created", response={"id": "resp_1", "status": "in_progress"})
        item = dict(type="function_call", name="read_fixture", call_id="c1", arguments="{}", id="fc1")
        self.event("response.output_item.added", item=item, output_index=0)
        self.event("response.output_item.done", item=item, output_index=0)
        time.sleep(0.25)
        self.event("response.completed", response=dict(id="resp_1", status="completed", usage={
            "input_tokens": 78, "output_tokens": 22, "total_tokens": 100,
            "input_tokens_details": {"cached_tokens": 14}, "output_tokens_details": {"reasoning_tokens": 8},
        }))


def check(client):
    def request(number, method, **params):
        client.stdin.write(json.dumps(dict(id=number, method=method, params=params)) + "\n")
        client.stdin.flush()
        for line in client.stdout:
            message = json.loads(line)
            if message.get("id") == number:
                return message["result"]
        raise AssertionError("Codex stopped before replying")

    # GIVEN an ephemeral thread and a tool that the caller will never execute
    request(1, "initialize", clientInfo={"name": "fixture", "version": "1"}, capabilities={"experimentalApi": True})
    started = request(2, "thread/start", model="gpt-5.4", modelProvider="fixture", experimentalRawEvents=True,
                      ephemeral=True, approvalPolicy="never", sandbox="read-only", environments=[],
                      dynamicTools=[dict(type="function", name="read_fixture", description="fixture",
                                         inputSchema={"type": "object", "properties": {}})])
    thread = started["thread"]["id"]
    turn = request(3, "turn/start", threadId=thread, environments=[], input=[{"type": "text", "text": "fixture"}])
    # WHEN a tool call precedes response completion THEN usage arrives without a tool answer
    pending = False
    for line in client.stdout:
        event = json.loads(line)
        if event.get("method") == "item/tool/call":
            pending = True
        if receipt := turn_usage(event, thread, turn["turn"]["id"]):
            assert pending and tokens(receipt, "codex")["total"] == 100
            return
    raise AssertionError("Missing usage for pending Codex tool")


with tempfile.TemporaryDirectory() as home, ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
    server.requests = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    command = ["codex", "app-server", "-c", 'model_provider="fixture"', "-c", 'model_providers.fixture.name="Fixture"',
               "-c", 'model_providers.fixture.wire_api="responses"', "-c", "features.shell_tool=false",
               "-c", f'model_providers.fixture.base_url="http://127.0.0.1:{server.server_port}/v1"']
    with subprocess.Popen(command, cwd=home, env={"HOME": home, "CODEX_HOME": home, "PATH": os.environ["PATH"]},
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as process:
        timer = threading.Timer(30, process.kill)
        timer.start()
        try:
            check(process)
            assert server.requests == 1
            print("PASS one Codex response measured before tool resolution")
        finally:
            timer.cancel()
            process.terminate()
