"""Start Windmill, persistent workers and the static Factory UI."""

import os
import secrets
import subprocess
from pathlib import Path

from compose_admin import bootstrap

root = Path(__file__).resolve().parents[1]
data = root / ".local/compose"
data.mkdir(parents=True, mode=0o700, exist_ok=True)
envfile = root / ".local/compose.env"
if not envfile.exists():
    envfile.write_text(
        "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) + "\nFACTORY_DATA_DIR=" + str(data) + "\n"
    )
    envfile.chmod(0o600)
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
subprocess.run(command + ["up", "--build", "-d", "ui"], check=True)
print("Factory: http://localhost:8787/ — Windmill UI token file:", data / "native-ui-token")
