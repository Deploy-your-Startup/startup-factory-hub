"""Run Compose through the real Windmill build, verification and review boundaries."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer

from engine_check import SearchModel, call, complete, connect, make_repo


class ComposeModel(SearchModel):
    def answer(self, messages):
        if messages[0]["role"] == "system":
            stage = json.loads(messages[1]["content"])["station"]
            if stage in ("implement", "review"):
                results = [json.loads(m["content"]) for m in messages if m["role"] == "tool"]
                if results:
                    assert results[-1]["exit_code"] == 0, stage
                commands = [
                    'test ! -S /var/run/docker.sock && test -z "$(docker ps -aq)" && docker compose up -d',
                    "docker compose exec -T web echo engine-ready",
                ]
                if len(results) < len(commands):
                    call = {
                        "id": f"compose-{len(results)}", "type": "function",
                        "function": {"name": "shell", "arguments": json.dumps({"command": commands[len(results)]})},
                    }
                    return self.respond({"role": "assistant", "content": None, "tool_calls": [call]}, False, False)
                assert "engine-ready" in results[1]["output"]
                self.server.checked.add(stage)
                if stage == "implement" and len(results) == 2:
                    return super().answer(messages[:2])
        super().answer(messages)


def main():
    data = Path("/factory-data")
    os.environ.update(
        WM_BASE_URL="http://windmill:8000", WM_WORKSPACE="gate-test",
        WM_TOKEN=(data / "native-admin-token").read_text().strip(), FACTORY_DATA=str(data),
    )
    folder = Path(tempfile.mkdtemp(dir=data))
    repo = make_repo(folder, "search")
    # GIVEN a local project with a service that stays up between tool calls
    (repo / "compose.yaml").write_text("services:\n  web: {image: 'alpine:3.23', command: 'sleep 300'}\n")
    with (repo / "check_search.py").open("a") as out:
        out.write("""
import subprocess
assert not subprocess.check_output(["docker", "ps", "-aq"])
subprocess.run(["docker", "compose", "run", "--rm", "web", "true"], check=True)
""")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "Check service lifecycle"], cwd=repo, check=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), ComposeModel) as model:
        model.calls = []
        model.checked = set()
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call("connect_provider", value=dict(
            name=folder.name, protocol="openai", model="fixture",
            base_url=f"http://127.0.0.1:{model.server_port}/v1", api_key="synthetic",
        ))
        # WHEN the order runs THEN each station receives a clean engine.
        run_id, _ = complete(connect(repo, folder.name), "Search with Compose", ["pass"])
        assert model.checked == {"implement", "review"}
        print("PASS Compose lifecycle", run_id)


if __name__ == "__main__":
    main()
