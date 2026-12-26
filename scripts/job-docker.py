#!/usr/bin/python3
"""Start a station-scoped Docker engine through the local runner, then use the real CLI.

A native agent session shares /engine with its engine. Its driver passes the request on.
"""

import os
from pathlib import Path
import socket
import sys
import time

session = os.environ.get("DOCKER_HOST") == "unix:///engine/docker.sock"
task = "/engine" if session else os.environ.get("JOB_ENGINE_REQUEST")
if not task:
    sys.exit("Docker requires a Factory project station with a local engine runner.")
path = Path(task)
endpoint = Path(os.environ["DOCKER_HOST"].removeprefix("unix://"))
if not endpoint.is_socket():
    request = path / "request"
    if not request.exists():
        temporary = path / str(os.getpid())
        temporary.write_text(socket.gethostname() + " " + endpoint.parent.name)
        temporary.replace(request)
    for _ in range(1200):
        if (path / "failed").exists():
            sys.exit("Factory engine failed. Continue without Docker. The owner finds the reason in the runner log.")
        if endpoint.is_socket():
            break
        heartbeat = path.parent / "heartbeat"
        if not session and (not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 15):
            sys.exit("Factory engine runner unavailable.")
        time.sleep(0.1)
    else:
        sys.exit("Timed out waiting for the Factory engine.")
os.execv("/usr/local/libexec/docker-cli", ["docker", *sys.argv[1:]])
