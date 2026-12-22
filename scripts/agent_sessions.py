"""One private container per native agent session. No host paths in requests."""

import json
import os
import re
import subprocess
import threading
import time
import uuid

LEASE_SECONDS = 60
MAX_SECONDS = 3700
IMAGE = re.compile(r"[a-z0-9][a-z0-9._/-]*(?::[a-zA-Z0-9_.-]+)?(?:@sha256:[0-9a-f]{64})?")


def exists(task, name):
    try:
        os.stat(name, dir_fd=task, follow_symlinks=False)
        return True
    except FileNotFoundError:
        return False


def options(request, base):
    memory, cache = request["memory_mb"], request["cache"]
    image = request.get("image") or base
    if type(memory) is not int or not 1024 <= memory <= 16384 or not re.fullmatch("[0-9a-f]{24}", cache):
        raise ValueError("Invalid session resources")
    if image != base and (not isinstance(image, str) or len(image) > 255 or not IMAGE.fullmatch(image)):
        raise ValueError("Invalid session image")
    return image, [
        "--pull=never", "--init", "--user=1000:1000", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--pids-limit=2048", f"--memory={memory}m", "--shm-size=1g", "--network=bridge",
        "--log-driver=local", "--log-opt=max-size=20m", "--workdir=/workspace",
        # Downloads survive between visits of one project. The home directory and every login do not.
        "--mount", f"type=volume,source=factory-cache-{cache},target=/cache",
        "--env=HOME=/home/agent", "--env=XDG_CACHE_HOME=/cache/xdg", "--env=MISE_DATA_DIR=/cache/mise",
        "--env=npm_config_cache=/cache/npm", "--env=UV_CACHE_DIR=/cache/uv",
        "--env=UV_PYTHON_INSTALL_DIR=/cache/python", "--env=PLAYWRIGHT_BROWSERS_PATH=/cache/playwright",
        "--entrypoint=/usr/bin/python3",
    ]


def serve(task, base, docker, remove, file_at):
    name = "factory-session-" + uuid.uuid4().hex
    result = {"error": "session"}
    try:
        with file_at(task, "request", "rb") as source:
            request = json.loads(source.read(65536))
        image, settings = options(request, base)
        docker("create", "--name", name, *settings, image, "-I", "/opt/factory/windmill_factory/agent_driver.py")
        with file_at(task, "input.tar", "rb") as source:
            docker("cp", "-", name + ":/", stdin=source, timeout=300)
        os.unlink("input.tar", dir_fd=task)  # It contains the login of this session.
        with file_at(task, "events", "xb") as events:
            process = subprocess.Popen(
                ["docker", "start", "--attach", name], stdin=subprocess.DEVNULL, stdout=events, stderr=subprocess.DEVNULL
            )
            result = supervise(task, name, process)
        with file_at(task, "output.tar", "xb") as target:
            docker("cp", name + ":/session/out/.", "-", stdout=target, timeout=300)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Agent session failed:", type(error).__name__, flush=True)
        result = {"error": "session", **{k: v for k, v in result.items() if k != "error"}}
    finally:
        remove("rm", "-f", "-v", name)
        try:
            with file_at(task, "reply", "x") as target:
                json.dump(result, target)
            os.rename("reply", "result", src_dir_fd=task, dst_dir_fd=task)
        except OSError:
            pass  # The worker already released the task.
        os.close(task)


def supervise(task, name, process):
    """A worker that disappears stops renewing its lease. Compare values, not clocks."""
    deadline = time.monotonic() + MAX_SECONDS
    lease, renewed, stopping = None, time.monotonic(), None
    while process.poll() is None:
        try:
            current = os.stat("lease", dir_fd=task, follow_symlinks=False).st_mtime_ns
        except FileNotFoundError:
            current = lease
        if current != lease:
            lease, renewed = current, time.monotonic()
        now = time.monotonic()
        if stopping is None and (exists(task, "stop") or now > deadline or now - renewed > LEASE_SECONDS):
            stopping = threading.Thread(
                target=subprocess.run, args=(["docker", "stop", "--time", "45", name],),
                kwargs=dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90), daemon=True,
            )
            stopping.start()
        time.sleep(0.3)
    state = json.loads(subprocess.check_output(["docker", "inspect", "-f", "{{json .State}}", name], timeout=30))
    return {"exit_code": state["ExitCode"], "out_of_memory": bool(state.get("OOMKilled"))}
