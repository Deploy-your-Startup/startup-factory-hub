"""Start the static Factory UI and transparent Windmill proxy; no Factory backend."""

import argparse
import os
import signal
import subprocess
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = root / ".local"
parser = argparse.ArgumentParser()
parser.add_argument("--restart", action="store_true")
args = parser.parse_args()
# Both PID names are checked once to support the old installation's cutover.
for name in ("api.pid", "ui.pid"):
    file = data / name
    if not file.exists():
        continue
    pid = int(file.read_text())
    try:
        command = Path(f"/proc/{pid}/cmdline").read_bytes().decode()
        owned = str(root) in command and ("app.server:app" in command or "serve-ui.mjs" in command)
        if not owned:
            continue
        if not args.restart:
            raise SystemExit("Factory is already running on port 8787.")
        os.kill(pid, signal.SIGTERM)
        for _ in range(40):
            if not Path(f"/proc/{pid}").exists():
                break
            time.sleep(0.25)
        else:
            raise SystemExit("Previous process is still shutting down.")
    except FileNotFoundError:
        pass
with (data / "ui.log").open("a") as log:
    process = subprocess.Popen(
        ["node", str(root / "scripts/serve-ui.mjs")],
        cwd=root,
        env=dict(os.environ, HOST="0.0.0.0"),
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
(data / "ui.pid").write_text(str(process.pid))
print("Factory UI started on port 8787. Run scripts/open-local.py to open it.")
