"""Private Docker engines for trusted, local project workers. No host paths in requests."""

import os
import re
import subprocess
import time
import uuid

IMAGE = "docker:29.3.0-dind-rootless@sha256:7b90623a6a8d610e766d0dda84f20c7fbafeefe68a83ba01ecb4d6921b777b49"


def serve(task, workers, docker, remove, file_at):
    name = "factory-engine-" + uuid.uuid4().hex
    try:
        with file_at(task, "request", "r") as source:
            worker, key = source.read(128).split()
        if worker not in workers or not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("Invalid worker or engine directory")
        container = workers[worker]
        volume = docker(
            "inspect", "-f",
            '{{range .Mounts}}{{if eq .Destination "/run/factory-engines"}}{{.Name}}{{end}}{{end}}',
            container,
        ).decode().strip()
        if not re.fullmatch("[0-9a-f]{64}", volume):
            raise ValueError("Expected a private worker volume")
        # Only the pinned rootless daemon needs outer privileges. No checkout,
        # Factory data, host socket, project flags or credentials are mounted.
        docker(
            "run", "--rm", "-d", "--name", name, "--privileged", "--memory=5g",
            "--pids-limit=2048", "--network=container:" + container,
            "--mount", f"type=volume,source={volume},volume-subpath={key},target=/engine",
            "--entrypoint=timeout", IMAGE, "-s", "TERM", "3600", "dockerd-entrypoint.sh",
            "dockerd", "--host=unix:///engine/docker.sock",
        )
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline:
            try:
                os.stat("request", dir_fd=task, follow_symlinks=False)
            except FileNotFoundError:
                return
            time.sleep(0.5)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Job engine failed:", type(error).__name__, flush=True)
        try:
            file_at(task, "failed", "x").close()
        except OSError:
            pass
    finally:
        remove("rm", "-f", "-v", name)
        os.close(task)
