"""Native integration suite. Isolated Windmill workspace; no paid model calls."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
commands = [
    [
        sys.executable,
        "scripts/install-windmill-native.py",
        "--workspace",
        "factory-native-test",
        "--data",
        ".local/native-test",
    ],
    [sys.executable, "tests/native/smoke.py"],
    [sys.executable, "tests/native/replay.py"],
    [sys.executable, "tests/native/line.py"],
    [sys.executable, "tests/native/lines.py"],
    [sys.executable, "tests/native/refinement.py"],
    [sys.executable, "tests/native/login.py"],
    [sys.executable, "tests/native/registry.py"],
    [sys.executable, "tests/native/scheduled.py"],
    [sys.executable, "tests/native/linked.py"],
    [sys.executable, "tests/native/routing.py"],
    [sys.executable, "tests/native/experiment_handoff.py"],
    ["node", "tests/native/browser.cjs"],
    ["node", "tests/experiment-handoff-browser.cjs"],
    ["node", "tests/factory-floor-browser.cjs"],
    ["node", "tests/factory-lines-browser.cjs"],
    ["node", "tests/reader-browser.cjs"],
    ["node", "tests/status-browser.cjs"],
    ["node", "tests/sprowi-personal-browser.cjs"],
    ["node", "tests/registry-browser.cjs"],
    ["node", "tests/campus-browser.cjs"],
    ["node", "tests/board-browser.cjs"],
    ["node", "tests/factory-runs-browser.cjs"],
    ["node", "tests/research-run-browser.cjs"],
    ["node", "tests/sprowi-browser.cjs"],
    ["node", "tests/line-browser.cjs"],
    ["node", "tests/workspace-controls-browser.cjs"],
    ["node", "tests/monitoring-browser.cjs"],
    ["node", "tests/linked-lines-browser.cjs"],
]
for command in commands:
    subprocess.run(command, cwd=root, env=os.environ, check=True)
