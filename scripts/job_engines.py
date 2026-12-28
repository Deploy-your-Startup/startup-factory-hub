"""Private Docker engines for trusted, local project workers. No host paths in requests."""

import os
import re
import subprocess
import time
import uuid

import image_cache

IMAGE = "docker:29.3.0-dind-rootless@sha256:7b90623a6a8d610e766d0dda84f20c7fbafeefe68a83ba01ecb4d6921b777b49"


def start(docker, name, neighbor, seconds, *mounts):
    """Start one daemon beside a container. It shares only the network and the named mounts."""
    cache = image_cache.address(docker, neighbor)
    # Only the pinned rootless daemon needs outer privileges. No Factory data,
    # host socket, project flags or credentials are mounted.
    docker(
        "run", "--rm", "-d", "--name", name, "--privileged", "--memory=5g",
        "--pids-limit=2048", "--network=container:" + neighbor, *mounts,
        "--entrypoint=timeout", IMAGE, "-s", "TERM", str(seconds), *image_cache.daemon(cache),
        "--host=unix:///engine/docker.sock", timeout=300,
    )


def wait(name, closed, seconds=90):
    """Return once the daemon answers. Without this check its clients would wait for a dead engine."""
    output, deadline = "", time.monotonic() + seconds
    while time.monotonic() < deadline and not closed.is_set():
        ready = subprocess.run(
            ["docker", "exec", "-e", "DOCKER_HOST=unix:///engine/docker.sock", name, "docker", "version"],
            capture_output=True, timeout=30,
        )
        if ready.returncode == 0:
            return
        logs = subprocess.run(
            ["docker", "logs", "--tail", "15", name],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30, text=True, errors="replace",
        )
        if logs.returncode:
            break  # The container is gone. Keep its last output.
        output = logs.stdout
        time.sleep(0.5)
    if not closed.is_set():
        raise RuntimeError("The Docker daemon did not start. " + output[-2000:])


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
        start(
            docker, name, container, 3600,
            "--mount", f"type=volume,source={volume},volume-subpath={key},target=/engine",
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
