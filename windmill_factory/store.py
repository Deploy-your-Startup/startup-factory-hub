"""Windmill resources/secrets are the persistent store; files hold Git and large artifacts."""

from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
import copy
import fcntl
import hashlib
import json
import os
import re
import threading
from pathlib import Path
from urllib.parse import quote

import httpx

_cache = {}
_listed = set()
SECRET_FIELDS = {"api_key", "git_token", "token", "access_token", "refresh_token", "id_token", "job_token"}


def workspace():
    return os.environ.get("WM_WORKSPACE", "factory")


def connection():
    url = os.environ.get("BASE_INTERNAL_URL", os.environ.get("WM_BASE_URL", "http://127.0.0.1:8800"))
    token = os.environ.get("WM_TOKEN", "")
    if not token:
        raise RuntimeError("The Windmill job access is missing.")
    return url.rstrip("/"), token


_client = ContextVar("windmill_client", default=None)


@contextmanager
def connection_pool():
    """Reuse the Windmill connection only within this state request."""
    with httpx.Client(timeout=30, trust_env=False) as client:
        token = _client.set(client)
        try:
            yield
        finally:
            _client.reset(token)


def request(method, path, body=None, *, missing=False):
    url, token = connection()
    pool = _client.get()
    with (nullcontext(pool) if pool else httpx.Client(timeout=30, trust_env=False)) as client:
        response = client.request(
            method, url + "/api" + path, headers={"Authorization": "Bearer " + token}, json=body
        )
    if missing and response.status_code == 404:
        return None
    if response.is_error:
        raise RuntimeError(f"Windmill HTTP {response.status_code}: {method} {path.split('?')[0]}")
    try:
        return response.json()
    except ValueError:
        return response.text.strip('"')


def api(path):
    return "/w/" + quote(workspace(), safe="") + path


def record_path(table, key):
    if not re.fullmatch(r"[a-z_]+", table) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(key)):
        raise ValueError("Invalid record key.")
    return f"f/factory/state_{table}_{key}"


def decode(value):
    if isinstance(value, dict):
        return {k: decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, str) and value.startswith("$var:f/factory/secret_"):
        return request("GET", api("/variables/get_value/" + value[5:]))
    return value


def encode(value, path, trail=""):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            location = trail + "/" + key
            if key in SECRET_FIELDS and isinstance(item, str) and item:
                secret = "f/factory/secret_" + hashlib.sha256((path + location).encode()).hexdigest()
                exists = request("GET", api("/variables/exists/" + secret))
                body = {"value": item, "is_secret": True, "description": "Factory credential"}
                if exists:
                    request("POST", api("/variables/update/" + secret), body)
                else:
                    request("POST", api("/variables/create"), {"path": secret, **body})
                result[key] = "$var:" + secret
            else:
                result[key] = encode(item, path, location)
        return result
    if isinstance(value, list):
        return [encode(item, path, trail + "/" + str(i)) for i, item in enumerate(value)]
    return value


def get(table, key):
    if key is None:
        return None
    if (table, key) == ("settings", "windmill"):
        url, token = connection()
        return {"url": url, "token": token}
    identity = (table, key)
    if identity not in _cache:
        record = request("GET", api("/resources/get/" + record_path(table, key)), missing=True)
        _cache[identity] = decode(record["value"]) if record else None
    return copy.deepcopy(_cache[identity])


def put(table, key, value):
    path = record_path(table, key)
    exists = request("GET", api("/resources/exists/" + path))
    encoded = encode(value, path)
    if exists:
        request("POST", api("/resources/update_value/" + path), {"value": encoded})
    else:
        request(
            "POST",
            api("/resources/create"),
            {
                "path": path,
                "value": encoded,
                "resource_type": "factory_record",
                "description": "Factory " + table,
            },
        )
    _cache[(table, key)] = copy.deepcopy(value)
    if table == "runs" and value.get("state") in {"completed", "stopped", "awaiting_approval", "needs_input"}:
        from . import order_runner
        if order_runner.enabled():
            order_runner.release(key)


def resource_keys(table, match=None):
    prefix = record_path(table, "placeholder").removesuffix("placeholder")
    # Windmill OSS 1.910 applies JSON containment to the stored value. The
    # list response contains metadata only. Read values of matching rows.
    query = "/resources/list?per_page=100&path_start=" + quote(prefix, safe="")
    if match:
        query += "&value=" + quote(json.dumps(match), safe="")
    page = 1
    while True:
        rows = request("GET", api(query + "&page=" + str(page)))
        for row in rows:
            if row["path"].startswith(prefix):
                yield row["path"][len(prefix):]
        if len(rows) < 100:
            break
        page += 1


def steps_for_run(run_id):
    if "steps" in _listed:
        return all_items("steps")
    # A partial lookup must never mark the whole table as loaded.
    return [step for key in resource_keys("steps", {"run_id": run_id})
            if (step := get("steps", key)) is not None]


def items_by_key(table):
    if table not in _listed:
        for key in resource_keys(table):
            get(table, key)
        _listed.add(table)
    return {
        key: copy.deepcopy(value) for (kind, key), value in _cache.items() if kind == table and value is not None
    }


def all_items(table):
    return list(items_by_key(table).values())


def invalidate():
    _cache.clear()
    _listed.clear()


class FileLock:
    """Reentrant lock across worker processes sharing the artifact volume."""

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.depth = 0
        self.handle = None

    def __enter__(self):
        self.lock.acquire()
        if self.depth == 0:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.handle = self.path.open("a")
            fcntl.flock(self.handle, fcntl.LOCK_EX)
            invalidate()
        self.depth += 1
        return self

    def __exit__(self, *args):
        self.depth -= 1
        if self.depth == 0:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            self.handle.close()
        self.lock.release()


def delete(table, key):
    request("DELETE", api("/resources/delete/" + record_path(table, key)), missing=True)
    _cache[(table, key)] = None


def delete_project(key):
    path = record_path("projects", key)
    secret = "f/factory/secret_" + hashlib.sha256((path + "/git_token").encode()).hexdigest()
    delete("projects", key)
    if request("GET", api("/variables/exists/" + secret)):
        request("DELETE", api("/variables/delete/" + secret))


def resume_gate(job_id, decision):
    """Resume only the nested flow currently waiting for this exact step."""
    import uuid

    gate = str(uuid.UUID(job_id))
    step = request("GET", api(f"/jobs_u/get/{gate}"))
    parent = str(uuid.UUID(step["parent_job"]))
    flow = request("GET", api(f"/jobs_u/get/{parent}"))
    status = flow.get("flow_status") or {}
    modules = status.get("modules", [])
    index = status.get("step", -1)
    waiting = modules[index] if 0 <= index < len(modules) else {}
    if waiting.get("type") != "WaitingForEvents" or waiting.get("job") != gate:
        raise ValueError("This question is no longer waiting for a decision.")
    request("POST", api(f"/jobs/flow/resume/{parent}"), decision)
