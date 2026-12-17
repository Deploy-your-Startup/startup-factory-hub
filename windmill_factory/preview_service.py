"""One isolated local slot per container. No Hub, Git or Docker credentials."""

import contextlib
import fcntl
import http.client
import json
import os
import re
import signal
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path


def write(root, data):
    tmp = root / "partial"
    tmp.write_text(json.dumps(data))
    tmp.replace(root / "result")


def ready(work, port):
    path = work / "ready.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 2048:
        return
    info = json.loads(path.read_text())
    route = info["path"]
    if not route.startswith("/") or route.startswith("//") or "#" in route:
        raise ValueError("Invalid preview path.")
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as client:
        try:
            client.request("GET", route)
            if client.getresponse().status == 200:
                return {"url": f"http://127.0.0.1:{port}{route}", "hint": info.get("hint", "")}
        except (OSError, http.client.HTTPException):
            return


def serve(root, port, work):
    request = json.loads((root / "request").read_text())
    if time.time() >= request["deadline"] or (root / "stop").exists():
        return
    source = work / "source"
    source.mkdir()
    with tarfile.open(root / "source.tar") as archive:
        archive.extractall(source, filter="data")
    (root / "source.tar").unlink()
    run_id, sha = root.name.split("-")
    env = dict(PATH=os.environ["PATH"], HOME=str(work), LANG="C.UTF-8",
               FACTORY_RUN_ID=run_id, FACTORY_SHA=sha, FACTORY_PORT=str(port),
               FACTORY_PREVIEW_FILE=str(work / "ready.json"))
    args = {}
    if os.getuid() == 0:
        subprocess.run(["chown", "-Rh", "65534:65534", str(work)], check=True)
        args.update(user=65534, group=65534, extra_groups=[])
    proc = subprocess.Popen(request["argv"], cwd=source, env=env, start_new_session=True, **args)
    try:
        while time.time() < request["deadline"] and not (root / "stop").exists():
            if proc.poll() is not None:
                write(root, {"pass": not request["preview"] and proc.returncode == 0})
                return
            if request["preview"] and (info := ready(work, port)):
                write(root, {"pass": True, "preview": dict(info, expires=request["expires"])})
                while proc.poll() is None and time.time() < request["expires"] and not (root / "stop").exists():
                    time.sleep(0.25)
                return
            time.sleep(0.25)
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=8)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def dispatch(root, port):
    with (root / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if (root / "ended").exists():
            return
        try:
            if not (root / "result").exists() and not (root / "started").exists():
                (root / "started").touch()
                with tempfile.TemporaryDirectory() as tmp:
                    serve(root, port, Path(tmp))
        finally:
            (root / "source.tar").unlink(missing_ok=True)
            if not (root / "result").exists():
                write(root, {"pass": False})
            (root / "ended").touch()


def main():
    queue = Path("/requests")
    queue.chmod(0o700)
    port = int(os.environ["FACTORY_PORT"])
    while True:
        for root in sorted(queue.iterdir()):
            if (not re.fullmatch("[a-f0-9]{12}-[a-f0-9]{40}", root.name)
                    or root.is_symlink() or (root / "ended").exists()):
                continue
            try:
                dispatch(root, port)
            except Exception as error:
                print("Release action failed:", type(error).__name__, flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
