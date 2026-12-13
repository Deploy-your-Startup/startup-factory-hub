"""Factories own a repository connection and a configuration; orders own execution attempts."""

import time
import uuid

import yaml

from windmill_factory import core


def legacy_factory(project):
    value = {
        "id": project["id"],
        "name": project["name"],
        "project_id": project["id"],
        "config": None,
        "created": time.time(),
    }
    core.put("factories", value["id"], value)
    return value


def migrate():
    if core.get("settings", "factories_migrated"):
        return
    linked = {f.get("project_id") for f in core.all_items("factories")}
    linked.update((a.get("factory") or {}).get("project_id") for a in core.all_items("archives"))
    for project in core.all_items("projects"):
        if project["id"] not in linked and not core.get("factories", project["id"]):
            legacy_factory(project)
    core.put("settings", "factories_migrated", {"version": 1})


def for_run(run):
    return run.get("factory_id") or run["project_id"]


def order_id(run):
    if run.get("order_id"):
        return run["order_id"]
    seen = {run["id"]}
    while run.get("parent_run_id") and run["parent_run_id"] not in seen:
        parent = core.get("runs", run["parent_run_id"])
        if not parent:
            break
        run = parent
        seen.add(run["id"])
    return run.get("order_id", run["id"])


def public(value):
    return {k: v for k, v in value.items() if k != "config"}


def require(factory_id):
    value = core.get("factories", factory_id)
    if not value:
        raise ValueError("Fabrik nicht gefunden.")
    return value


def create(name, project_id=None, *, registry=None):
    if not name.strip() or len(name.strip()) > 80:
        raise ValueError("Gib der Fabrik einen Namen mit höchstens 80 Zeichen.")
    if project_id and not core.get("projects", project_id):
        raise ValueError("Repository nicht gefunden.")
    with core.LOCK:
        flow = dict(core.FLOW)
        flow.pop("project_access", None)
        value = {
            "id": uuid.uuid4().hex[:12],
            "name": name.strip(),
            "project_id": project_id,
            "created": time.time(),
            "config": yaml.safe_dump(flow, sort_keys=False, allow_unicode=True),
        }
        if registry:
            value["registry"] = registry
        core.put("factories", value["id"], value)
    return public(value)


def update(factory_id, name, project_id=None):
    if not name.strip() or len(name.strip()) > 80:
        raise ValueError("Gib der Fabrik einen Namen mit höchstens 80 Zeichen.")
    if project_id and not core.get("projects", project_id):
        raise ValueError("Repository nicht gefunden.")
    with core.LOCK:
        value = require(factory_id)
        value.update(name=name.strip(), project_id=project_id)
        core.put("factories", factory_id, value)
    return public(value)


def default_for_project(project_id):
    choices = [f for f in core.all_items("factories") if f.get("project_id") == project_id]
    if not choices:
        migrate()
        choices = [f for f in core.all_items("factories") if f.get("project_id") == project_id]
    if len(choices) > 1:
        raise ValueError("Dieses Repository gehört zu mehreren Fabriken. Bitte eine Fabrik auswählen.")
    if not choices:
        raise ValueError("Für dieses Repository fehlt eine Fabrik.")
    return choices[0]
