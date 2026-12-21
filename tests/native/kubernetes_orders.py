"""Two real orders for an isolated, synthetic-only Windmill workspace. See deploy/runners."""

from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import engine_check as engine

# Each job must see its own checkout and scratch marker throughout the overlapping checks.
PROBE = """
import errno, os, socket, time
from pathlib import Path

own = Path("fixture-" + side)
scratch = Path("/tmp/marker-" + side)
assert own.read_text().startswith("synthetic-")
assert not Path("fixture-" + peer).exists()
assert Path("/etc/hostname").read_text().startswith("order-")
assert os.geteuid() != 0
assert not any(k in os.environ for k in ("DATABASE_URL","WM_TOKEN","KUBECONFIG","GITHUB_TOKEN"))
for path in (".git", "/factory-data", "/admin", "/queue", "/var/run/docker.sock",
             "/var/run/secrets/kubernetes.io/serviceaccount/token"):
    assert not Path(path).exists()
for family in (socket.AF_INET, socket.AF_INET6):
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        try:
            socket.socket(family, kind)
        except OSError as error:
            assert error.errno in {errno.EACCES, errno.EPERM}
        else:
            raise AssertionError("Network socket creation was allowed")
first = not scratch.exists()
scratch.write_text(own.read_text())
for _ in range(80 if first else 1):
    assert not Path("/tmp/marker-" + peer).exists()
    assert scratch.read_text() == own.read_text()
    time.sleep(0.25)
Path("/tmp/checked-" + side).touch()
"""


def prepare(root, side, peer):
    repo = engine.make_repo(root, side)
    (repo / ("fixture-" + side)).write_text("synthetic-" + os.urandom(16).hex())
    check = repo / "check_empty_state.py"
    check.write_text(f"side, peer = {side!r}, {peer!r}\n" + PROBE + check.read_text())
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "Check the offline project boundary"], cwd=repo, check=True)
    return engine.connect(repo, f"Search {side} {root.name[-6:]}")


def main():
    if sys.argv[1:] == ["model"]:
        server = ThreadingHTTPServer(("127.0.0.1", 9457), engine.SearchModel)
        server.calls = []
        server.serve_forever()
    if sys.argv[1:] != ["orders"] or os.environ.get("SYNTHETIC_ORDERS") != "1":
        raise RuntimeError("Explicit synthetic workspace required.")
    provider = engine.store.get("settings", "provider") or {}
    if (provider.get("model"), provider.get("base_url"), provider.get("api_key")) != (
        "fixture",
        "http://127.0.0.1:9457/v1",
        "synthetic-pilot-only",
    ):
        raise RuntimeError("A local simulated provider is required.")
    root = Path(tempfile.mkdtemp(prefix="parallel-", dir=engine.DATA))
    first = prepare(root, "alpha", "beta")
    second = prepare(root, "beta", "alpha")
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(engine.complete, first, "Search with rework", ["failed", "pass"])
        b = pool.submit(engine.complete, second, "Search without matches", ["pass"])
        for task in (a, b):
            run_id, _ = task.result()
            run = engine.store.get("runs", run_id)
            print("Delivered", run_id, run["delivery"]["sha"], run["rework"], flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        import traceback

        print(
            "Failed",
            type(error).__name__,
            [frame.lineno for frame in traceback.extract_tb(error.__traceback__)],
        )
        sys.exit(1)
