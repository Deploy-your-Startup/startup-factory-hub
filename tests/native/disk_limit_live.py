"""The Compose limit for free space must reach real jobs, because Windmill starts them with a cleaned environment."""

import os
import subprocess

from read_answers import request

CHECK = '.venv/bin/python -c "from windmill_factory import disk; disk.require()"'


def job(limit=""):
    """Run the installed preamble of the station job, then the check on the real disks."""
    script = request("GET", "/scripts/get/p/f/factory/execute_stage", "native-admin-token").json()["content"]
    preamble, separator, _ = script.partition("\nexec ")
    assert separator
    return subprocess.run(
        ["bash", "-c", preamble + "\n" + limit + "\n" + CHECK, "job", "{}"],
        env={"PATH": os.environ["PATH"]}, capture_output=True, text=True,
    ), preamble


enough, preamble = job()
assert "export FACTORY_MIN_FREE_GB=5.0" in preamble
assert enough.returncode == 0, enough.stderr
low, _ = job("export FACTORY_MIN_FREE_GB=9999")
assert low.returncode and "Not enough free disk space." in low.stderr
print("The limit for free space applies to installed jobs.")
