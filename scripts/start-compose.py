"""Start Windmill, persistent workers and the static Factory UI."""

import argparse
import json
import os
import sys
import time
import secrets
import subprocess
from pathlib import Path

from compose_admin import bootstrap

root = Path(__file__).resolve().parents[1]
data = root / ".local/compose"
data.mkdir(parents=True, mode=0o700, exist_ok=True)
# Create it as the local user. Docker would create a missing mount as root.
(data / "attachments/inbox").mkdir(parents=True, mode=0o700, exist_ok=True)
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--portfolio", "--sprowi-hub", dest="sprowi_hub", type=Path, help="Trusted portfolio workspace")
parser.add_argument("--review-engine", default="")
parser.add_argument("--review-model", default="")
options = parser.parse_args()
review_config = root / ".local/portfolio-review.json"
if options.sprowi_hub:
    hub = options.sprowi_hub.resolve()
    subprocess.run([sys.executable, str(root / "scripts/migrate-sprowi.py"), str(hub), "--apply"], check=True)
    if review_config.exists() and json.loads(review_config.read_text())["hub"] != str(hub):
        parser.error("The local worker belongs to another portfolio.")
    review_config.write_text(
        json.dumps({"hub": str(hub), "engine": options.review_engine, "model": options.review_model})
    )
elif options.review_engine or options.review_model:
    parser.error("Model options need --sprowi-hub.")
subprocess.run([sys.executable, str(root / "windmill_factory/local_skills.py"), "--data", str(data)], check=True)
envfile = root / ".local/compose.env"
if not envfile.exists():
    envfile.write_text(
        "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) + "\nFACTORY_DATA_DIR=" + str(data) + "\n"
    )
    envfile.chmod(0o600)
if not os.environ.get("HUB_REVISION"):
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True)
    os.environ["HUB_REVISION"] = head.stdout.strip() if head.returncode == 0 else ""
command = ["docker", "compose", "--env-file", str(envfile)]
os.chdir(root)
subprocess.run(command + ["up", "--build", "-d", "windmill", "worker", "control"], check=True)
bootstrap(command, data / "windmill-admin-password")
subprocess.run(
    command
    + [
        "exec",
        "-T",
        "worker",
        "/opt/factory/.venv/bin/python",
        "scripts/install-windmill-native.py",
        "--data",
        "/factory-data",
        "--base-url",
        "http://windmill:8000",
        "--password-file",
        "/factory-data/windmill-admin-password",
    ],
    cwd=root,
    check=True,
)
subprocess.run(command + ["up", "--build", "-d", "ui", "backup"], check=True)
# A host process owns Docker. Never expose the host socket to Windmill or to project commands.
workers = subprocess.check_output(command + ["ps", "-q", "worker"], text=True).splitlines()
container = workers[0]
image = subprocess.check_output(["docker", "inspect", "-f", "{{.Image}}", container], text=True).strip()
queue = data / "sandbox-queue"
queue.mkdir(mode=0o700, exist_ok=True)
marker = root / ".local/sandbox-generation"
marker.write_text(container)
with (root / ".local/sandbox-runner.log").open("a") as log:
    runner = subprocess.Popen(
        [sys.executable, "-I", str(root / "scripts/sandbox-runner.py"), str(queue), image,
         "--generation", str(marker), container, "--workers", *workers],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
    )
if review_config.exists():
    settings = json.loads(review_config.read_text())
    heartbeat = data / "portfolio-review/heartbeat"
    if not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 45:
        with (root / ".local/portfolio-review-worker.log").open("a") as log:
            process = subprocess.Popen(
                [
                    sys.executable,
                    str(root / "scripts/portfolio-review-worker.py"),
                    "--line-orders",
                    "--data",
                    str(data),
                    "--hub",
                    settings["hub"],
                    "--engine",
                    settings["engine"],
                    "--model",
                    settings["model"],
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        for _ in range(50):
            if heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 5:
                break
            if process.poll() is not None:
                raise RuntimeError(
                    "The Sprowi worker could not start. See .local/portfolio-review-worker.log."
                )
            time.sleep(0.1)
print("Factory: http://localhost:8787/ — Windmill UI token file:", data / "native-ui-token")
