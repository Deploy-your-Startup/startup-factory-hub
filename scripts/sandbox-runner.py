"""Local Docker bridge. Project commands never receive the host Docker socket or choose a host path."""

import argparse
import concurrent.futures
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_sessions  # noqa: E402
import image_cache  # noqa: E402
import job_engines  # noqa: E402
from windmill_factory.sandbox import policy  # noqa: E402


def docker(*args, **kwargs):
    return subprocess.run(
        ["docker", *args],
        check=True,
        timeout=kwargs.pop("timeout", 60),
        stderr=subprocess.DEVNULL,
        stdout=kwargs.pop("stdout", subprocess.PIPE),
        **kwargs,
    ).stdout


def remove(*args):
    with contextlib.suppress(subprocess.SubprocessError):
        docker(*args)


def gateway(resources, name, image, network):
    bridge = name + "-net"
    docker(
        "network",
        "create",
        "--internal",
        "--ipv4=false",
        "--ipv6",
        "--opt",
        "com.docker.network.bridge.gateway_mode_ipv6=isolated",
        bridge,
    )
    resources.callback(remove, "network", "rm", bridge)
    proxy = name + "-proxy"
    hosts = sorted(set(network["allow"]) - set(network["deny"]))
    docker(
        "create",
        "--name",
        proxy,
        "--read-only",
        "--cap-drop=ALL",
        "--user=65534:65534",
        "--memory=128m",
        "--pids-limit=32",
        "--entrypoint=python3",
        image,
        "-I",
        "/opt/factory/windmill_factory/sandbox_proxy.py",
        json.dumps(hosts),
    )
    resources.callback(remove, "rm", "-f", "-v", proxy)
    docker("network", "connect", bridge, proxy)
    docker("start", proxy)
    for _ in range(50):
        if b"ready" in docker("logs", proxy):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Sandbox gateway failed.")
    addr = json.loads(docker("inspect", "-f", "{{json .NetworkSettings.Networks}}", proxy))[bridge][
        "GlobalIPv6Address"
    ]
    url = f"http://[{addr}]:3128"
    return ["--network", bridge, "--dns", "127.0.0.1", "-e", "HTTPS_PROXY=" + url, "-e", "https_proxy=" + url]


def execute(task, request, base):
    settings = policy(request["settings"])
    deadline = min(float(request["deadline"]), time.time() + 3600)
    if not settings["enabled"] or not time.time() < deadline <= time.time() + 3600:
        raise ValueError("Expired request")
    argv = request["command"]
    if isinstance(argv, str):
        argv = ["/bin/sh", "-c", argv]
    if not isinstance(argv, list) or not argv or not all(isinstance(v, str) for v in argv):
        raise ValueError("Invalid command")
    image = settings["image"] or base
    name = "factory-sandbox-" + uuid.uuid4().hex
    with contextlib.ExitStack() as resources:
        network = settings["network"]
        options = ["--network", "none" if network["mode"] == "disabled" else "bridge"]
        if network["mode"] == "restricted":
            options = gateway(resources, name, base, network)
        docker(
            "create",
            "--pull=never",
            "--name",
            name,
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=256",
            "--log-driver=local",
            "--log-opt=max-size=1m",
            "--memory=1g",
            "--cpus=1",
            "--workdir=/workspace",
            "--env=HOME=/tmp",
            *options,
            "--entrypoint=" + argv[0],
            image,
            *argv[1:],
        )
        resources.callback(remove, "rm", "-f", "-v", name)
        with file_at(task, "input.tar", "rb") as source:
            docker("cp", "-", name + ":/workspace/", stdin=source)
        if time.time() >= deadline:
            raise TimeoutError()
        docker("start", name)
        status = subprocess.run(
            ["docker", "wait", name],
            capture_output=True,
            check=True,
            timeout=max(0.1, deadline - time.time()),
        )
        output = subprocess.run(
            ["docker", "logs", "--tail", "1000", name],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=15,
            check=True,
        ).stdout
        with file_at(task, "output.tar", "xb") as target:
            docker("cp", name + ":/workspace/.", "-", stdout=target)
        return {"exit_code": int(status.stdout), "output": output[-24000:].decode(errors="replace")}


def file_at(directory, name, mode):
    def opener(path, flags):
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory)

    return open(name, mode, opener=opener)


def process(task, image):
    try:
        try:
            with file_at(task, "request", "rb") as source:
                result = execute(task, json.loads(source.read(1048576)), image)
        except (TimeoutError, subprocess.TimeoutExpired):
            result = {"exit_code": 124, "output": "Sandbox timed out.", "timed_out": True}
        except Exception:
            result = {"error": "Sandbox failed. Check Docker, the local image and network settings."}
        with file_at(task, "reply", "x") as target:
            json.dump(result, target)
        os.rename("reply", "result", src_dir_fd=task, dst_dir_fd=task)
    finally:
        os.close(task)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("queue", type=Path)
    parser.add_argument("image")
    parser.add_argument("--generation", nargs=2)
    parser.add_argument("--workers", nargs="+", default=[])
    args = parser.parse_args()
    workers = {key[:12]: key for key in args.workers}
    args.queue.mkdir(exist_ok=True, mode=0o700)
    root = os.open(args.queue, os.O_DIRECTORY | os.O_NOFOLLOW)
    for _ in range(50):
        try:
            fcntl.flock(root, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            time.sleep(0.1)
    else:
        return
    # Orders do not wait for it. An engine without the cache downloads directly.
    threading.Thread(target=image_cache.prepare, args=(docker,), daemon=True).start()
    next_check = 0
    with (
        concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool,
        concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(workers))) as engines,
        concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(workers))) as sessions,
    ):
        while True:
            if args.generation:
                marker, container = args.generation
                if Path(marker).read_text() != container:
                    return
                if time.monotonic() >= next_check:
                    if docker("inspect", "-f", "{{.State.Running}}", container).strip() != b"true":
                        return
                    next_check = time.monotonic() + 30
            with file_at(root, "heartbeat", "a") as heartbeat:
                os.utime(heartbeat.fileno())
            for key in os.listdir(root):
                if not re.fullmatch("(task|engine|session)-[a-z0-9_]{8}", key):
                    continue
                try:
                    task = os.open(key, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
                except OSError:
                    continue
                try:
                    os.stat("request", dir_fd=task, follow_symlinks=False)
                    file_at(task, "claimed", "x").close()
                except OSError:
                    os.close(task)
                    continue
                if key.startswith("engine-"):
                    engines.submit(job_engines.serve, task, workers, docker, remove, file_at)
                elif key.startswith("session-"):
                    sessions.submit(agent_sessions.serve, task, args.image, docker, remove, file_at)
                else:
                    pool.submit(process, task, args.image)
            time.sleep(0.2)


if __name__ == "__main__":
    main()
