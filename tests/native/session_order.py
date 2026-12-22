"""Real Windmill order whose build and review run as native Claude Code and Codex sessions."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer

import yaml

from engine_check import SearchModel, call, complete, connect, make_repo


def main(address):
    data = Path("/factory-data")
    os.environ.update(
        WM_BASE_URL="http://windmill:8000", WM_WORKSPACE="gate-test",
        WM_TOKEN=(data / "native-admin-token").read_text().strip(), FACTORY_DATA=str(data),
    )
    from windmill_factory import store

    folder = Path(tempfile.mkdtemp(dir=data))
    with ThreadingHTTPServer(("127.0.0.1", 0), SearchModel) as model:
        model.calls = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        call("connect_provider", value=dict(
            name=folder.name, protocol="openai", model="fixture",
            base_url=f"http://127.0.0.1:{model.server_port}/v1", api_key="synthetic",
        ))
        # GIVEN two accounts for the real CLIs and a project that opts in for two stations
        providers = store.get("settings", "model_providers")
        for key, protocol in (("sessionclaude", "anthropic"), ("sessioncodex", "responses")):
            providers[key] = dict(id=key, name=key, protocol=protocol, model="claude-fixture-search",
                                  base_url=address, api_key="synthetic-session-key")
        store.put("settings", "model_providers", providers)
        repo = make_repo(folder, "search")
        path = repo / "factory.yaml"
        playbook = yaml.safe_load(path.read_text())
        stations = playbook["workflows"]["feature"]["stations"]
        stations["implement"].update(harness={"type": "claude-code"}, runner={"memory_mb": 1536},
                                     provider_id="sessionclaude", model="claude-fixture-search")
        stations["review"].update(harness={"type": "auto"}, runner={"memory_mb": 1536},
                                  provider_id="sessioncodex", model="claude-fixture-review")
        path.write_text(yaml.safe_dump(playbook, sort_keys=False))
        subprocess.run(["git", "commit", "-qam", "Use native agent sessions"], cwd=repo, check=True)
        # WHEN the order runs THEN both sessions finish and the ordinary checks still decide
        run_id, _ = complete(connect(repo, folder.name), "Search with sessions", ["pass"])
        assert "implement" not in model.calls and "review" not in model.calls
        steps = {step["stage"]: step for step in call("run", run_id=run_id)["steps"]}
        assert steps["implement"]["result"]["summary"] == "Native search finished."
        assert steps["review"]["result"]["summary"] == "Native review finished."
        jobs = data / "jobs"
        for stage in ("implement", "review"):
            folder = jobs / steps[stage]["id"]
            receipt, = [json.loads(p.read_text()) for p in (folder / "usage").glob("*.json")]
            assert receipt["native_session"] and receipt["state"] == "done" and receipt["total"] >= 220
            assert "synthetic-session-key" not in (folder / "session.json").read_text()
        events = json.loads((jobs / steps["implement"]["id"] / "session.json").read_text())["events"]
        assert any("CHECKED" in event["text"] for event in events if event["role"] == "tool")
        print("PASS native sessions in a Windmill order", run_id)


if __name__ == "__main__":
    main(sys.argv[1])
