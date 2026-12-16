"""Stop only this local instance; retain all files and databases."""

import os
import signal
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
data = root / ".local"
for name in ("ui.pid", "wm-control-2.pid", "wm-control.pid", "wm-worker-4.pid", "wm-worker-3.pid", "wm-worker-2.pid", "wm-worker.pid", "wm-server.pid"):
    path = data / name
    if path.exists():
        pid = int(path.read_text())
        try:
            command = Path(f"/proc/{pid}/cmdline").read_bytes().decode()
            if str(root) in command and ("windmill" in command or "serve-ui.mjs" in command):
                os.kill(pid, signal.SIGTERM)
                print("Stopped", name.removesuffix(".pid"))
        except FileNotFoundError:
            pass
subprocess.run(["docker", "stop", "factory-mvp-db"], stdout=subprocess.DEVNULL, check=True)
print("Stopped. Application data retained.")
