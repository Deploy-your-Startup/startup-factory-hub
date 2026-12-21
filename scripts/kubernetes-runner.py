"""Private Hub command controller. Only this process needs Kubernetes permissions."""

import concurrent.futures
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from windmill_factory import order_workspace  # noqa: E402

ROOT = Path("/queue")
NAMESPACE = "factory-runners"
LABEL = "factory.dev/runner"
PROGRAM = Path(order_workspace.__file__).read_text()
IMAGE = os.environ["RUNNER_IMAGE"]


def kubectl(*args, data=None, timeout=15):
    return subprocess.run(
        ["kubectl", "-n", NAMESPACE, *args], input=data, capture_output=True, timeout=timeout, check=True
    ).stdout


def manifest(name):
    container = dict(
        name="runner",
        image=IMAGE,
        imagePullPolicy="Never",
        command=["sleep", "1800"],
        securityContext=dict(
            readOnlyRootFilesystem=True, allowPrivilegeEscalation=False, capabilities={"drop": ["ALL"]}
        ),
        resources={
            "requests": {"cpu": "25m", "memory": "64Mi"},
            "limits": {"cpu": "1200m", "memory": "768Mi"},
        },
        volumeMounts=[{"name": "scratch", "mountPath": "/tmp"}],
    )
    spec = dict(
        automountServiceAccountToken=False,
        enableServiceLinks=False,
        restartPolicy="Never",
        terminationGracePeriodSeconds=1,
        containers=[container],
        securityContext=dict(
            runAsNonRoot=True,
            runAsUser=65532,
            runAsGroup=65532,
            seccompProfile=dict(type="Localhost", localhostProfile="factory-offline.json"),
        ),
        volumes=[dict(name="scratch", emptyDir=dict(medium="Memory", sizeLimit="256Mi"))],
    )
    labels = {LABEL: "true"}
    return dict(
        apiVersion="batch/v1",
        kind="Job",
        metadata=dict(name=name, labels=labels),
        spec=dict(
            backoffLimit=0,
            activeDeadlineSeconds=1800,
            ttlSecondsAfterFinished=15,
            template=dict(metadata=dict(labels=labels), spec=spec),
        ),
    )


def remove(name):
    kubectl("delete", "job", name, "--ignore-not-found", "--wait=false")
    print("Released", name, flush=True)


def exchange(pod, task, request, canceled):
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output:
        source.write(json.dumps(request).encode())
        source.seek(0)
        with subprocess.Popen(
            ["kubectl", "-n", NAMESPACE, "exec", "-i", pod, "--", "python3", "-I", "-S", "-c", PROGRAM],
            stdin=source,
            stdout=output,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                while process.poll() is None:
                    if canceled() or os.fstat(output.fileno()).st_size > order_workspace.MAX_MESSAGE:
                        raise TimeoutError()
                    time.sleep(0.1)
                if process.returncode:
                    raise RuntimeError()
            finally:
                if process.poll() is None:
                    process.kill()
        output.seek(0)
        response = output.read(order_workspace.MAX_MESSAGE + 1)
        if len(response) > order_workspace.MAX_MESSAGE:
            raise ValueError()
        return json.loads(response)


class Lease:
    def __init__(self, order):
        self.name = f"order-{order[:16]}-{uuid.uuid4().hex[:8]}"
        self.release = ROOT / ("release-" + order)
        self.pod = None
        self.last = time.monotonic()
        self.future = None
        self.failed = False

    def execute(self, task, request):
        def canceled():
            return self.release.exists() or not task.is_dir() or time.time() >= request["deadline"]

        try:
            if canceled():
                raise TimeoutError()
            if self.pod is None:
                kubectl("create", "-f", "-", data=json.dumps(manifest(self.name)).encode())
                until = time.monotonic() + 45
                while not canceled() and time.monotonic() < until:
                    pods = json.loads(kubectl("get", "pods", "-l", "job-name=" + self.name, "-o", "json"))
                    if len(pods["items"]) == 1 and pods["items"][0]["status"]["phase"] == "Running":
                        self.pod = pods["items"][0]["metadata"]["name"]
                        print("Ready", self.pod, flush=True)
                        break
                    time.sleep(0.5)
                if not self.pod:
                    raise TimeoutError()
            response = exchange(self.pod, task, request, canceled)
            self.failed = bool(response.get("timed_out") or response.get("missing"))
        except Exception as error:
            print("Failed", self.name, type(error).__name__, flush=True)
            self.failed = True
            response = {"error": True}
        finally:
            self.last = time.monotonic()
        if task.is_dir():
            try:
                (task / "answer").write_text(json.dumps(response))
                (task / "answer").replace(task / "result")
            except FileNotFoundError:
                self.failed = True


def tick(leases, pool):
    for order, lease in list(leases.items()):
        if not lease.future.done():
            continue
        if lease.failed or lease.release.exists() or time.monotonic() - lease.last > 90:
            remove(lease.name)
            del leases[order]
    for release in ROOT.glob("release-*"):
        if release.name[8:] not in leases:
            release.unlink(missing_ok=True)
    for task in ROOT.glob("task-*"):
        if not (task / "request").exists():
            continue
        try:
            with (task / "request").open("rb") as stream:
                request = json.load(stream)
            order = request.pop("order")
            if not re.fullmatch("[a-f0-9]{32}", order):
                raise ValueError()
            if order not in leases and len(leases) >= 2:
                continue
            lease = leases.get(order)
            if lease and not lease.future.done():
                continue
            (task / "request").rename(task / "claimed")
        except FileNotFoundError:
            continue
        if lease is None:
            leases[order] = lease = Lease(order)
        lease.future = pool.submit(lease.execute, task, request)
    (ROOT / "heartbeat").touch()


def main():
    with (ROOT / "controller.lock").open("w") as lock, concurrent.futures.ThreadPoolExecutor(2) as pool:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for job in json.loads(kubectl("get", "jobs", "-l", LABEL + "=true", "-o", "json"))["items"]:
            remove(job["metadata"]["name"])
        for task in ROOT.glob("task-*/claimed"):
            if not (task.parent / "result").exists():
                task.write_text('{"error":true}')
                task.replace(task.parent / "result")
        leases = {}
        while True:
            tick(leases, pool)
            time.sleep(0.2)


if __name__ == "__main__":
    main()
