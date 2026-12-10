"""Compatibility entry point: provision native Windmill scripts and flows."""

import subprocess
import sys
from pathlib import Path

subprocess.run(
    [sys.executable, str(Path(__file__).with_name("install-windmill-native.py")), *sys.argv[1:]], check=True
)
