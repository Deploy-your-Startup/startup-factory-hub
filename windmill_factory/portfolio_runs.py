"""Authenticated hall starts. Git inputs come from the owner's staged order."""

import hashlib
import json
import uuid
from datetime import datetime, timezone

import httpx

from windmill_factory import core, ideas, portfolio_flow, store
from windmill_factory.errors import ActionError
from windmill_factory.portfolio_storage import order_key, read, save


def order_for(hall):
    order = read(core.DATA / "portfolio-orders" / (hall["name"] + ".json"))
    if order and order["inputs"]["playbook_sha256"] == hall["digest"]:
        return order
    return None


def current_order(hall, receipt):
    staged = order_for(hall)
    if receipt and receipt.get("direct"):
        direct = core.DATA / "portfolio-job-orders" / (receipt["job"] + ".json")
        path = core.DATA / "portfolio-orders" / (hall["name"] + ".json")
        if direct.exists() and (not staged or path.stat().st_mtime_ns < direct.stat().st_mtime_ns):
            return read(direct)
    return staged


def latest(hall):
    path = core.DATA / "portfolio-latest" / (hall["name"] + ".json")
    entry = read(path)
    if entry is None or entry["playbook_sha256"] != hall["digest"]:
        return None
    return reconcile(entry)


def reconcile(entry):
    if entry.get("outcome") != "running":
        return entry
    job = store.request("GET", store.api("/jobs_u/get/" + entry["job"]), missing=True)
    if job is None or "success" not in job:
        active = core.DATA / "portfolio-review" / "requests" / (entry["job"] + ".json")
        if active.exists():
            return {**entry, "active_review": True}
        return entry
    if job["success"]:
        entry.update(job["result"])
    else:
        entry.update(outcome="error", findings=["Windmill could not complete the run."])
    save(core.DATA / "portfolio-runs" / (entry["job"] + ".json"), entry)
    path = core.DATA / "portfolio-latest" / (entry["project"] + ".json")
    if (read(path) or {}).get("job") == entry["job"]:
        save(path, entry)
    return entry


def report(job):
    try:
        job = str(uuid.UUID(job))
    except ValueError:
        raise ActionError(404) from None
    with core.LOCK:
        entry = read(core.DATA / "portfolio-runs" / (job + ".json"))
        if not entry:
            entry = next(
                (
                    v
                    for path in (core.DATA / "portfolio-latest").glob("*.json")
                    if (v := read(path)) and v.get("job") == job
                ),
                None,
            )
        if not entry:
            research = ideas.research_run(core.DATA, job)
            if research is None:
                raise ActionError(404)
            return {**research, "kind": "discovery"}
        result = reconcile(entry)
        if result.get("next") and not result.get("next_label"):
            order = read(core.DATA / "portfolio-orders" / (entry["project"] + ".json"))
            if order and order["inputs"]["playbook_sha256"] == entry["playbook_sha256"]:
                station = order["line"]["stations"].get(result["next"])
                if station:
                    result = {**result, "next_label": station["label"]}
    return {**result, "steps": run_steps(job, result["outcome"] != "running")}


def run_steps(job, finished):
    path = core.DATA / "portfolio-traces" / (job + ".json")
    cached = read(path)
    if cached is not None:
        return cached
    steps = []
    complete = True

    def children(parent):
        nonlocal complete
        for module in (parent.get("flow_status") or {}).get("modules", []):
            key = module["id"]
            if not module.get("job"):
                complete = False
                continue
            child_id = str(uuid.UUID(module["job"]))
            child = store.request("GET", store.api("/jobs_u/get/" + child_id), missing=True)
            if child is None:
                complete = False
            elif key == "route":
                children(child)
            elif key in ("prepare", "plan_review", "route_ready", "route_failed"):
                payload = (child.get("args") or {}).get("payload")
                inputs = json.loads(payload) if isinstance(payload, str) else payload or {}
                fields = (
                    ("brief", "interface", "resources", "revision", "playbook_sha256")
                    if key == "prepare"
                    else ("receipt", "request", "station", "edges", "checks", "outcome", "findings", "next")
                )
                step = {field: child.get(field) for field in ("success", "duration_ms", "started_at")}
                output = child.get("result")
                # Failed Windmill jobs can include stack traces and worker internals.
                if child.get("success") is False:
                    output = {"outcome": "error"}
                steps.append(
                    {
                        **step,
                        "id": key,
                        "inputs": {k: inputs[k] for k in fields if k in inputs},
                        "output": output,
                    }
                )
                if child.get("success") is None:
                    complete = False

    try:
        root = store.request("GET", store.api("/jobs_u/get/" + job), missing=True)
        if root:
            children(root)
    except (RuntimeError, ValueError, httpx.RequestError):
        complete = False
    if finished and complete and len(steps) >= 2:
        save(path, steps)
    return steps


def history():
    projects = {}
    files = (core.DATA / "portfolio-runs").glob("*.json")
    for path in sorted(files, key=lambda p: p.stat().st_mtime, reverse=True):
        entry = read(path)
        rows = projects.setdefault(entry["project"], [])
        if len(rows) < 10:
            rows.append({k: entry.get(k) for k in ("job", "title", "outcome", "started")})
    return projects


def snapshot():
    catalog = read(core.DATA / "portfolio.json")
    if catalog:
        with core.LOCK:
            catalog["discovery_runs"] = ideas.history(core.DATA)
            recent = history()
            for hall in catalog["halls"]:
                hall["runs"] = recent.get(hall["name"], [])
                receipt = latest(hall)
                order = current_order(hall, receipt)
                if order:
                    hall["order"] = {
                        "title": order["title"],
                        "revision": order["inputs"]["revision"],
                        "key": order_key(order),
                    }
                if receipt and order and receipt.get("outcome") != "running":
                    brief = order["inputs"]["brief"].encode()
                    if (
                        receipt["revision"] != order["inputs"]["revision"]
                        or receipt.get("brief_sha256") != hashlib.sha256(brief).hexdigest()
                    ):
                        receipt = None
                hall["receipt"] = receipt
    return catalog


def module_labels(modules):
    """Keep the original display names without persisting script contents or args."""
    labels = {}
    for module in modules:
        if module.get("summary"):
            labels[module["id"]] = module["summary"]
        value = module["value"]
        for branch in value.get("branches", []):
            labels.update(module_labels(branch["modules"]))
        labels.update(module_labels(value.get("default", [])))
    return labels


def start(project, key, *, prepared=None):
    with core.LOCK:
        catalog = read(core.DATA / "portfolio.json") or {}
        hall = next((h for h in catalog.get("halls", []) if h["name"] == project), None)
        if not hall or (prepared and prepared["inputs"]["playbook_sha256"] != hall["digest"]):
            raise ActionError(409, "The line has changed. Please reload.")
        previous = latest(hall)
        order = prepared or current_order(hall, previous)
        if not prepared and order and order != order_for(hall):
            prepared = order
        if not order or order_key(order) != key:
            raise ActionError(
                409, "The prepared order has changed. Please open the factory again."
            )
        if previous and previous.get("outcome") == "running":
            if previous.get("order_key", key) != key:
                raise ActionError(409, "Another order is already running on this production line.")
            return previous
        job = str(uuid.uuid4())
        request = {"job": job, "project": project, "order_key": key, "revision": order["inputs"]["revision"]}
        if prepared:
            save(core.DATA / "portfolio-job-orders" / (job + ".json"), order)
            request["direct"] = True
        definition = portfolio_flow.preview(order["line"], order["inputs"], request)
        try:
            store.request("POST", store.api("/jobs/run/preview_flow?job_id=" + job), definition)
        except RuntimeError:
            if not store.request("GET", store.api("/jobs_u/get/" + job), missing=True):
                raise
        receipt = {
            "step_labels": module_labels(definition["value"]["modules"]),
            "job": job,
            "project": project,
            "title": order["title"],
            "direct": bool(prepared),
            "order_key": key,
            "started": datetime.now(timezone.utc).isoformat(),
            "revision": order["inputs"]["revision"],
            "playbook_sha256": hall["digest"],
            "station": order["line"]["entry"],
            "brief_sha256": hashlib.sha256(order["inputs"]["brief"].encode()).hexdigest(),
            "outcome": "running",
            "findings": [],
            "checks": [],
        }
        save(core.DATA / "portfolio-runs" / (job + ".json"), receipt)
        save(core.DATA / "portfolio-latest" / (project + ".json"), receipt)
        return receipt
