"""Scripted stand-in for the Anthropic and OpenAI model endpoints of real CLI sessions.

It decides from the conversation it receives, so a pause and a continued session behave like
one conversation. It runs in a container because session containers cannot reach the host.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SHOT = "/tmp/shot.png"
# The call the session prompt recommends. It needs no download.
LOOK = f"""node -e "
const {{chromium}} = require('/usr/local/lib/node_modules/playwright-core');
(async () => {{
  const browser = await chromium.launch({{executablePath: '/usr/bin/chromium'}});
  const page = await browser.newPage({{viewport: {{width: 360, height: 640}}}});
  await page.goto('http://127.0.0.1:8123/feature.txt');
  console.log('BROWSER', await page.innerText('body'));
  await page.screenshot({{path: '{SHOT}'}});
  await browser.close();
}})();" """
FIRST = (
    "echo built > feature.txt; rm old.txt; mkdir -p node_modules && echo dep > node_modules/dep; "
    "id -u; ls -d /factory-data /var/run/docker.sock; git log --oneline | wc -l; "
)
SERVER = "python3 -m http.server 8123 >/dev/null 2>&1"
SECOND = "curl -fsS http://127.0.0.1:8123/feature.txt && " + LOOK
SEARCH = """cat > search.py <<'PYTHON'
def search(query):
    matches = [entry for entry in ("Apple", "Pear") if query.lower() in entry.lower()]
    return matches, "" if matches else "No matches"
PYTHON
cat .factory-inputs-*/proposal.md && python3 -B check_search.py && echo CHECKED"""
# A stack like in a real project: a built image, a folder from the checkout and a published port.
STACK = """set -e
test ! -S /var/run/docker.sock && test ! -S /engine/docker.sock
mkdir -p site && echo from-compose > site/feature.txt
printf 'FROM nginx:1.29-alpine\\nRUN echo ready > /ready\\n' > Dockerfile
cat > compose.yaml <<'YAML'
services:
  web:
    build: .
    command: sh -c "cat /ready > /usr/share/nginx/html/written.txt && exec nginx -g 'daemon off;'"
    volumes: ["./site:/usr/share/nginx/html"]
    ports: ["8123:80"]
YAML
docker compose up -d --build 2>&1 | tail -5
"""
PLAY = """set -e
curl -fsS --retry 20 --retry-delay 1 --retry-all-errors http://127.0.0.1:8123/feature.txt
docker compose exec -T web cat /ready
docker run --rm -v /:/engine-root:ro nginx:1.29-alpine ls -d /engine-root/workspace /engine-root/session || true
""" + LOOK
PAUSE = "touch /tmp/waiting; sleep 300"


def step(done, mode, image, repaired):
    if mode == "pause" and done == 1:
        return "shell", PAUSE
    if mode == "resumed":
        return "text", json.dumps({"status": "pass", "summary": f"Continued after {done} results."})
    if mode == "compose" and done < 3:
        return ("shell", STACK) if done == 0 else ("shell", PLAY) if done == 1 else ("image", SHOT)
    if mode in ("search", "review"):
        if done == 0:
            return "shell", SEARCH if mode == "search" else "grep -c 'No matches' search.py; echo leftover > note.tmp"
        return "text", json.dumps({"status": "pass", "summary": f"Native {mode} finished."})
    if done == 0:
        return "server", FIRST
    if done == 1:
        return "shell", SECOND
    if done == 2:
        return "image", SHOT
    answer = json.dumps({"status": "pass" if image else "failed", "summary": "Image seen." if image else "Blind."})
    return "text", answer if repaired or mode != "prose" else "All finished without a result object."


class Model(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(self.server.seen).encode())

    do_HEAD = do_GET

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        text = json.dumps(body)
        mode = body["model"].rpartition("-")[2] if "fixture" in body["model"] else ""
        if "The session was paused and continues now" in text:
            mode = "resumed"
        repaired = "was not the required JSON object" in text
        self.server.seen.append({
            "path": self.path, "body": body,
            "key": self.headers.get("x-api-key") or self.headers.get("authorization"),
        })
        if mode == "denied":
            self.send_response(401)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"type":"error","error":{"type":"authentication_error","message":"private-detail"}}')
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        if self.path.split("?")[0].endswith("/messages"):
            self.anthropic(body, mode, repaired)
        else:
            self.openai(body, mode, repaired)

    def event(self, kind, **value):
        self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **value})}\n\n".encode())

    def anthropic(self, body, mode, repaired):
        blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
        results = [b for b in blocks if b["type"] == "tool_result"]
        image = any(isinstance(b.get("content"), list) and any(c["type"] == "image" for c in b["content"]) for b in results)
        kind, value = step(len(results), mode, image, repaired) if body.get("tools") else ("text", "Title")
        block = {"type": "text", "text": ""}
        delta = {"type": "text_delta", "text": value}
        if kind != "text":
            name = "Read" if kind == "image" else "Bash"
            value += "nohup " + SERVER + " & sleep 1" if kind == "server" else ""
            arguments = {"file_path": value} if kind == "image" else {"command": value, "description": "Work"}
            block = {"type": "tool_use", "id": f"toolu_{len(results)}", "name": name, "input": {}}
            delta = {"type": "input_json_delta", "partial_json": json.dumps(arguments)}
        number = len(self.server.seen)
        self.event("message_start", message={
            "id": f"msg_{number}", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 1},
        })
        self.event("content_block_start", index=0, content_block=block)
        self.event("content_block_delta", index=0, delta=delta)
        self.event("content_block_stop", index=0)
        stop = {"stop_reason": "end_turn" if kind == "text" else "tool_use", "stop_sequence": None}
        self.event("message_delta", delta=stop, usage={"output_tokens": 10})
        self.event("message_stop")

    def openai(self, body, mode, repaired):
        results = [i for i in body["input"] if i.get("type") in ("function_call_output", "custom_tool_call_output")]
        image = "data:image/png;base64" in json.dumps(body["input"])
        kind, value = step(len(results), mode, image, repaired)
        number = len(self.server.seen)
        names = {tool.get("name") for tool in body.get("tools", [])}
        if kind == "text":
            item = {"type": "message", "id": f"msg_{number}", "role": "assistant", "status": "completed",
                    "content": [{"type": "output_text", "text": value, "annotations": []}]}
        else:
            if kind == "image":
                name, arguments = "view_image", {"path": value}
            elif "exec_command" in names:
                value += SERVER if kind == "server" else ""
                name, arguments = "exec_command", {"cmd": value, "yield_time_ms": 3000 if kind == "server" else 30000}
            else:
                name, arguments = "shell_command", {"command": value}
            item = {"type": "function_call", "id": f"fc_{number}", "call_id": f"call_{len(results)}",
                    "name": name, "arguments": json.dumps(arguments)}
        response = {"id": f"resp_{number}", "object": "response", "status": "in_progress", "output": []}
        self.event("response.created", response=response)
        self.event("response.output_item.done", output_index=0, item=item)
        self.event("response.completed", response={
            **response, "status": "completed", "output": [item],
            "usage": {"input_tokens": 100, "input_tokens_details": {"cached_tokens": 0}, "output_tokens": 10,
                      "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 110},
        })


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Model)
    server.seen = []
    server.serve_forever()
