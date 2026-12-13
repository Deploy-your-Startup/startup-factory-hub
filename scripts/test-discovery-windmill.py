"""Use an isolated Compose test installation and an already verified batch. No model calls."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

root = Path(__file__).resolve().parents[1]
local = root / ".local"
data = local / "compose"
binding = local / "portfolio-review.json"
if (data / "portfolio.json").exists() or binding.exists() or (data / "portfolio-review/heartbeat").exists():
    sys.exit("Use a fresh dedicated test Hub.")
port = int(os.environ["FACTORY_HUB_PORT"])
token = (data / "native-ui-token").read_text().strip()
env = dict(
    os.environ,
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_NOSYSTEM="1",
    GIT_AUTHOR_NAME="Fixture",
    GIT_AUTHOR_EMAIL="test@example.invalid",
    GIT_COMMITTER_NAME="Fixture",
    GIT_COMMITTER_EMAIL="test@example.invalid",
)
with tempfile.TemporaryDirectory() as tmp:
    factory = Path(tmp).resolve()

    def run(*args):
        return subprocess.check_output(args, cwd=factory, env=env, text=True)

    (factory / "projects.yaml").write_text("projects: []")
    (factory / ".startup-factory.yml").write_text("schema: 1")
    run("git", "init", "-q")
    run("git", "add", "-A")
    run("git", "commit", "-qm", "fixture")
    run(sys.executable, root / "scripts/migrate-sprowi.py", factory, "--apply")
    day = "2026-01-02"
    archive = factory / ".factory-hub/sprowi/discovery/state/history" / day
    (archive / "ideas").mkdir(parents=True)
    ideas = []
    for rank in [1, 2, 3]:
        name = f"00{rank}-test-{rank}.md"
        title = f"Example {rank}"
        (archive / "ideas" / name).write_text(f"# {title}\n\n## Rank\n\n{rank}\n")
        ideas.append(dict(rank=rank, file=name, title=title))
    (archive / "batch.json").write_text(json.dumps(dict(day=day, status="complete", ideas=ideas)))
    binding.write_text(json.dumps(dict(hub=str(factory))))
    catalog = data / "portfolio.json"
    catalog.write_text('{"halls":[],"ideas":[]}')
    worker = subprocess.Popen(
        [sys.executable, root / "scripts/portfolio-review-worker.py", "--hub", factory], env=env
    )
    try:
        for _ in range(50):
            if (data / "portfolio-review/heartbeat").exists():
                break
            time.sleep(0.1)
        for _ in range(2):
            job = run(root / "scripts/sprowi.sh", "discover", "run", "--date", day).strip().split()[-1]
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/w/factory/jobs_u/get/{job}",
                headers={"Authorization": "Bearer " + token},
            )
            for _ in range(60):
                with urllib.request.urlopen(req, timeout=5) as response:
                    state = json.load(response)
                if "success" in state:
                    break
                time.sleep(0.5)
            assert state.get("success") and state["result"].get("data") == {"job": job, "ideas": 3}, (
                state.get("result")
            )
            assert json.loads(catalog.read_text())["discovery_job"] == job
        assert run("git", "rev-list", "--count", "HEAD").strip() == "2"
        print("PASS two native discovery jobs, three ideas, one filing commit")
    finally:
        worker.terminate()
        worker.wait()
        binding.unlink()
        catalog.unlink()
        (data / "portfolio-review/heartbeat").unlink(missing_ok=True)
