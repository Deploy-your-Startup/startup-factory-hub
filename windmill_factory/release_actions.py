"""Bridge a verified delivery to the optional, uncredentialed action service."""

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import core, product_review


def directory(run):
    key = run["id"] + "-" + run["delivery"]["sha"]
    if not re.fullmatch(r"[a-f0-9]{12}-[a-f0-9]{40}", key):
        raise ValueError("Invalid delivery identity.")
    return core.DATA / "release-actions" / key


def submit(run, repo, station):
    root = directory(run)
    key = station["action"]
    argv = run["harness"]["actions"][key]["argv"]
    root.parent.mkdir(parents=True, exist_ok=True)
    if not root.exists():
        with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
            work = Path(tmp)
            subprocess.run(["git", "-C", str(repo), "archive", "-o", str(work / "source.tar"),
                            run["delivery"]["sha"]], check=True, timeout=30)
            (work / "request").write_text(json.dumps({
                "argv": argv, "preview": station.get("preview", False),
                "deadline": time.time() + 180, "expires": int(time.time()) + 86400,
            }))
            # Publish atomically. TemporaryDirectory only cleans its original path.
            work.rename(root)
    return "pending", "Waiting for " + key + ".", {}


def stop(run):
    if (run.get("release_decision") or {}).get("managed_preview"):
        root = directory(run)
        root.mkdir(parents=True, exist_ok=True)
        (root / "stop").touch()


def finish(run_id):
    """Wait outside the global state lock. Only the original job may finalize once."""
    from . import feature_execution

    run = core.get("runs", run_id)
    if (run.get("release_decision") or {}).get("target") != "pending":
        return
    root = directory(run)
    try:
        request = json.loads((root / "request").read_text())
    except (ValueError, OSError):
        root.mkdir(parents=True, exist_ok=True)
        request = {"deadline": 0, "preview": True}
    limit = min(time.time() + 185, request["deadline"] + 3)
    while time.time() < limit and not (root / "result").exists():
        time.sleep(0.25)
    try:
        result = json.loads((root / "result").read_text())
        ok = result["pass"] is True
        if ok and request["preview"]:
            raw = json.dumps(result["preview"])
            ok = bool(product_review.preview(raw, run["delivery"]["sha"])) and not (root / "ended").exists()
    except (OSError, KeyError, ValueError, TypeError):
        ok = False
    with core.LOCK:
        run = core.get("runs", run_id)
        decision = run["release_decision"]
        if decision["target"] != "pending":
            return
        outcome, target = ("pass", "complete") if ok else ("failed", "stop")
        message = "Release action passed." if ok else "Release action failed or timed out. Check the preview service."
        for item in [decision, decision["steps"][-1]]:
            item.update(outcome=outcome, target=target, summary=message)
        if ok and request["preview"]:
            decision["managed_preview"] = raw
        if not ok:
            (root / "stop").touch()
            (root / "source.tar").unlink(missing_ok=True)
            run["publish_error"] = message
        core.put("runs", run_id, run)
        if ok:
            feature_execution.on_complete(run, core.get("steps", run["history"][-1]))
