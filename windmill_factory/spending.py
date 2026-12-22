"""Usage beyond one attempt, in small append-only files instead of a scan over all runs.

Each model call adds one line before and one after the request. The last line for a call counts.
No prompts, responses or credentials.
"""

import json
import os
import time

from windmill_factory import core

WINDOW = 86400
# An unfinished or successful call without reported usage counts like an average measured
# call: 92M tokens and 92 USD in 1,590 calls. Otherwise a silent provider would never
# reach a limit.
RESERVE = {"total": 60_000, "api_usd": 0.06}


def order_file(order_id):
    return core.DATA / "spending" / "orders" / (order_id + ".jsonl")


def day_file(project_id, moment):
    return core.DATA / "spending" / "days" / project_id / (time.strftime("%Y-%m-%d", time.gmtime(moment)) + ".jsonl")


def append(path, line):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.parent.name == "days" and not path.exists():
        cutoff = time.time() - 3 * WINDOW
        for old in path.parent.glob("*.jsonl"):
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
    # One write per line keeps entries of parallel orders apart. The leading line break
    # separates this entry from one that a crash cut short.
    handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(handle, ("\n" + json.dumps(line) + "\n").encode())
    finally:
        os.close(handle)


def read(path):
    calls = {}
    try:
        text = path.read_text()
    except FileNotFoundError:
        return calls
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        calls[entry["id"]] = entry
    return calls


def record(run, entry):
    """Store one measured call for its order and its project."""
    if not run.get("project_id"):
        return
    line = {k: entry[k] for k in ("id", "started", "total", "api_usd", "reported_usd", "state") if k in entry}
    # A failed call stays unmeasured. The repeat and restart caps bound such calls.
    if "total" not in line and entry.get("state") != "failed":
        line.update(RESERVE)
    append(order_file(order_id(run)), line)
    append(day_file(run["project_id"], entry["started"]), line)


def order_id(run):
    from windmill_factory import factories

    return factories.order_id(run)


def adopt(attempts):
    """Add calls from attempts that ran before this ledger existed."""
    known = read(order_file(order_id(attempts[0])))
    for run in attempts:
        for step in run["history"]:
            for path in (core.DATA / "jobs" / step / "usage").glob("*.json"):
                if path.stem not in known:
                    record(run, json.loads(path.read_text()))


def order(run):
    return list(read(order_file(order_id(run))).values())


def day(run):
    """All calls of the project in the last 24 hours. A calendar day would reset overnight."""
    now = time.time()
    calls = read(day_file(run["project_id"], now - WINDOW)) | read(day_file(run["project_id"], now))
    return [entry for entry in calls.values() if entry["started"] > now - WINDOW]
