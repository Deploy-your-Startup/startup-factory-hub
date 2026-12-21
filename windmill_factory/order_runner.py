"""Windmill side of the optional offline Kubernetes command boundary."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

from . import order_workspace


def enabled():
    return os.environ.get("FACTORY_KUBERNETES_RUNNERS") == "1"


def queue():
    return Path(os.environ["FACTORY_DATA"]) / "order-queue"


def key(run_id):
    if not isinstance(run_id, str) or not run_id:
        raise ValueError("Missing order identity.")
    return hashlib.sha256(run_id.encode()).hexdigest()[:32]


def release(run_id):
    root = queue()
    if root.is_dir():
        (root / ("release-" + key(run_id))).touch()


def run(run_id, workdir, command, seconds):
    root = queue()
    heartbeat = root / "heartbeat"
    if not heartbeat.is_file() or time.time() - heartbeat.stat().st_mtime > 15:
        raise RuntimeError("Kubernetes runner controller unavailable.")
    work = Path(workdir)
    deadline = time.time() + seconds
    request = dict(
        order=key(run_id), command=command, deadline=deadline, files=order_workspace.snapshot(work)
    )
    payload = json.dumps(request).encode()
    if len(payload) > order_workspace.MAX_MESSAGE:
        raise ValueError("Workspace request too large.")
    with tempfile.TemporaryDirectory(dir=root, prefix="task-") as directory:
        task = Path(directory)
        (task / "partial").write_bytes(payload)
        (task / "partial").replace(task / "request")
        while not (task / "result").is_file():
            if time.time() >= deadline:
                return dict(exit_code=124, output="Runner timeout.", timed_out=True)
            time.sleep(0.1)
        result = json.loads((task / "result").read_bytes())
        if result.get("missing"):
            raise FileNotFoundError("Runner command unavailable.")
        if "error" in result:
            raise RuntimeError("Kubernetes runner failed.")
        if result.get("timed_out"):
            return dict(exit_code=124, output="Runner timeout.", timed_out=True)
        if type(result.get("exit_code")) is not int or not isinstance(result.get("output"), str):
            raise ValueError("Invalid runner response.")
        with tempfile.TemporaryDirectory(dir=work.parent) as scratch:
            order_workspace.restore(Path(scratch), result["files"])
            for child in work.iterdir():
                if child.name != ".git":
                    if child.is_symlink() or not child.is_dir():
                        child.unlink()
                    else:
                        shutil.rmtree(child)
            for child in Path(scratch).iterdir():
                child.rename(work / child.name)
        return {"exit_code": result["exit_code"], "output": result["output"][-24000:]}
