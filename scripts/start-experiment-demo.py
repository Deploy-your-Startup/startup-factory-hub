"""Install the Hub experiment demo in its dedicated loopback Windmill runtime."""

import os
import subprocess
import sys
from pathlib import Path

from compose_admin import bootstrap

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / ".local/demo"
RUNTIME = DEMO / "runtime"
WORKSPACE = "engine-e-demo"
UPSTREAM = "http://127.0.0.1:18951"


def main():
    RUNTIME.mkdir(parents=True, exist_ok=True)
    (DEMO / "native-test").mkdir(exist_ok=True)
    command = [
        "docker", "compose", "--project-directory", str(ROOT),
        "-f", str(ROOT / "tests/fixtures/experiment-demo/compose.yaml"),
    ]
    subprocess.run([*command, "up", "-d", "--no-build"], cwd=ROOT, check=True)
    bootstrap(command, RUNTIME / "windmill-admin-password")
    subprocess.run(
        [
            *command, "exec", "-T", "worker",
            ".venv/bin/python", "scripts/install-windmill-native.py",
            "--workspace", WORKSPACE, "--data", "/factory-data", "--base-url", "http://windmill:8000",
            "--password-file", "/factory-data/windmill-admin-password",
        ],
        cwd=ROOT, check=True,
    )
    seed = subprocess.check_output(
        [sys.executable, "tests/native/prepare_experiment_demo.py", "--data", str(RUNTIME)],
        env={**os.environ, "WM_BASE_URL": UPSTREAM}, cwd=ROOT, text=True,
    ).strip()
    print("Produktexperiment öffnen: http://127.0.0.1:18952" + seed, flush=True)
    subprocess.run(
        ["node", "scripts/serve-ui.mjs"], cwd=ROOT, check=True,
        env={
            **os.environ, "HOST": "127.0.0.1", "PORT": "18952", "WM_WORKSPACE": WORKSPACE,
            "WM_BASE_URL": UPSTREAM, "FACTORY_LOCAL_UI_KEY_FILE": str(RUNTIME / "native-ui-token"),
        },
    )


if __name__ == "__main__":
    main()
