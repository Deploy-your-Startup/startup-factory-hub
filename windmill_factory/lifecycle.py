"""Coordinate the catalog write with Factory Hub records under the registry and state locks."""

import time
import uuid
from contextlib import contextmanager

from . import attachments, coach, core, factories, local_catalog, portfolio_runs, registry_git, spending, store
from .catalog_edit import identity
from .portfolio_storage import read


@contextmanager
def locked():
    with store.FileLock(core.DATA / "project-registry.lock"), core.LOCK:
        yield


def portfolio():
    return read(core.DATA / "portfolio.json")


def project_entry(project):
    entry = {"name": project["name"], "repo": project.get("catalog_source") or project["source"]}
    if project.get("ref", "HEAD") != "HEAD":
        entry["ref"] = project["ref"]
    return entry


def write(entry, remove=False, archive=False):
    connection = core.get("settings", "project_registry")
    if portfolio() is not None:
        if connection:
            raise ValueError("Two project registries are active. Please clarify the assignment first.")
        return local_catalog.change(core.DATA, entry, remove, archive)
    if not connection:
        raise ValueError("Please connect a project registry first.")
    original, projects = registry_git.change(connection, entry, remove)
    connection.update(projects=projects, synced_at=time.time(), last_attempt=time.time(), error=None)
    core.put("settings", "project_registry", connection)
    return original


def link(factory, project):
    """Name-only drafts are local until a repository is known."""
    connection = core.get("settings", "project_registry")
    if not connection and portfolio() is None:
        return
    entry = project_entry(project)
    old = factory.get("registry")
    if old and identity(project_entry(old)) != identity(entry):
        raise ValueError("This factory already belongs to another repository or branch.")
    for other in core.all_items("factories"):
        if other["id"] == factory["id"]:
            continue
        target = other.get("registry") or core.get("projects", other.get("project_id"))
        if target and identity(project_entry(target)) == identity(entry):
            raise ValueError("The repository is already registered. Please open the existing factory.")
    if old:
        entry["name"] = old["name"]
        project["name"] = old["name"]
    if not old or not old.get("active") or old["catalog"] != catalog_id():
        write(entry)
    factory["registry"] = {
        "name": entry["name"],
        "source": entry["repo"],
        "ref": project.get("ref", "HEAD"),
        "active": True,
        "catalog": connection["source"] if connection else "portfolio",
        "imported": True,
    }


def save_project(value, factory_id):
    with locked():
        factory = (
            factories.require(factory_id)
            if factory_id
            else {
                "id": value["id"],
                "name": value["name"],
                "created": time.time(),
                "config": None,
            }
        )
        link(factory, value)
        factory["project_id"] = value["id"]
        core.put("projects", value["id"], value)
        core.put("factories", factory["id"], factory)
        return factory["id"]


def details(name, project_id, factory_id=None):
    if not name.strip():
        raise ValueError("Please enter a name.")
    with locked():
        factory = factories.require(factory_id) if factory_id else {"id": uuid.uuid4().hex[:12]}
        if project_id != factory.get("project_id"):
            project = core.get("projects", project_id)
            if not project:
                raise ValueError("Please choose a repository.")
            link(factory, project)
        if factory_id:
            factory.update(name=name.strip(), project_id=project_id)
            core.put("factories", factory_id, factory)
            return factories.public(factory)
        return factories.create(name, project_id, registry=factory.get("registry"))


def transition(key, op, name):
    with locked():
        if op == "restore":
            archived = core.get("archives", key)
            if not archived or archived["name"] != name:
                raise ValueError("Archive not found.")
            if core.get("factories", key):
                raise ValueError("This factory is already active.")
            if archived["entry"]:
                if any(
                    (f.get("registry") or {}).get("name") == archived["entry"]["name"]
                    for f in core.all_items("factories")
                ):
                    raise ValueError("This project is already active.")
                if archived["catalog"] != catalog_id():
                    raise ValueError("Please connect the original project registry.")
                write(archived["entry"])
            if archived["factory"]:
                core.put("factories", key, archived["factory"])
            store.delete("archives", key)
            return {"restored": key}

        halls = (portfolio() or {}).get("halls", [])
        factory = None if key.startswith("portfolio:") else factories.require(key)
        if not name or name != (factory["name"] if factory else key.removeprefix("portfolio:")):
            raise ValueError("Please confirm the current factory name.")
        target = (factory or {}).get("registry") or core.get("projects", (factory or {}).get("project_id"))
        hall_name = target["name"] if target else name
        hall = next((h for h in halls if h["name"] == hall_name), None) if target or not factory else None
        if not factory and not hall:
            raise ValueError("Factory not found.")
        if hall:
            if not hall.get("repo_hash") or (
                target and local_catalog.fingerprint(target["source"]) != hall["repo_hash"]
            ):
                raise ValueError("Check the portfolio assignment and update the portfolio worker.")
            if (portfolio_runs.latest(hall) or {}).get("outcome") == "running":
                raise ValueError("Please end the portfolio line first.")
        runs = [r for r in core.all_items("runs") if factories.for_run(r) == key]
        if any(r["state"] not in {"completed", "stopped"} for r in runs):
            raise ValueError("Please end all open runs first.")
        for other in core.all_items("factories"):
            if other["id"] == key:
                continue
            linked = other.get("registry") or core.get("projects", other.get("project_id"))
            if linked and (
                (hall and linked["name"] == hall_name)
                or (target and identity(project_entry(linked)) == identity(project_entry(target)))
            ):
                raise ValueError("Another factory exists for this repository. Check the assignment.")
        entry = None
        if hall:
            entry = write({"name": hall_name, "repo_hash": hall["repo_hash"]}, True, op == "archive")
        elif factory.get("registry", {}).get("active"):
            if target["catalog"] != catalog_id():
                raise ValueError("Please connect the original project registry.")
            entry = write(project_entry(target), True)
        if op == "archive":
            archive_id = key if factory else uuid.uuid4().hex
            core.put(
                "archives",
                archive_id,
                {"id": archive_id, "name": name, "factory": factory, "entry": entry, "catalog": catalog_id()},
            )
        elif factory:
            for chat in coach.history():
                if chat["factory_id"] == key:
                    coach.delete(chat["id"])
            run_ids = {r["id"] for r in runs}
            for step in core.all_items("steps"):
                if step["run_id"] in run_ids:
                    store.delete("steps", step["id"])
            for run in runs:
                store.delete("runs", run["id"])
                attachments.remove(factories.order_id(run))
        if factory:
            store.delete("factories", key)
            if op == "delete":
                remove_unused_projects({factory.get("project_id"), *(r["project_id"] for r in runs)})
        return {"removed": key}


def catalog_id():
    return (core.get("settings", "project_registry") or {}).get("source", "portfolio")


def remove_unused_projects(candidates):
    used = {f.get("project_id") for f in core.all_items("factories")}
    used.update((a.get("factory") or {}).get("project_id") for a in core.all_items("archives"))
    used.update(r["project_id"] for r in core.all_items("runs"))
    for project_id in candidates - used - {None}:
        store.delete_project(project_id)


def delete_order(factory_id, order_id, task):
    """Delete a whole terminal order, never a single attempt or a shared result."""
    with core.LOCK:
        factories.require(factory_id)
        all_runs = core.all_items("runs")
        runs = [r for r in all_runs if factories.for_run(r) == factory_id and factories.order_id(r) == order_id]
        if not runs:
            raise ValueError("Order not found or already deleted.")
        latest = max(runs, key=lambda r: (r["created"], r["id"]))
        if task != latest["task"]:
            raise ValueError("The order has changed. Reopen the deletion dialog.")
        if any(r["state"] not in {"completed", "stopped"} for r in runs):
            raise ValueError("Stop all active attempts before deleting this order.")
        if any(r["state"] == "completed" and not r.get("release_decision") and (
            r.get("flow", {}).get("routing") or r.get("flow", {}).get("release_check") or r.get("workflow_route")
        ) for r in runs):
            raise ValueError("Wait for the delivery check to finish before deleting this order.")
        run_ids = {r["id"] for r in runs}
        for other in all_runs:
            if other["id"] in run_ids:
                continue
            references = {item.get("run_id") for item in other.get("run_inputs", [])}
            references.update([other.get("parent_run_id"), (other.get("experiment_source") or {}).get("run_id")])
            if references & run_ids:
                raise ValueError("Another order uses this result. Delete the dependent order first.")
        # Factory conversations remain independent. Remove only chats attached to these attempts.
        for chat in coach.history():
            if chat.get("run_id") in run_ids and chat.get("scope") != "factory":
                coach.delete(chat["id"])
        for step in core.all_items("steps"):
            if step.get("run_id") in run_ids:
                store.delete("steps", step["id"])
        for run in runs:
            store.delete("runs", run["id"])
        attachments.remove(order_id)
        # The daily project usage stays. Deleting an order must not free its share.
        spending.order_file(order_id).unlink(missing_ok=True)
        return {"deleted": order_id, "run_ids": sorted(run_ids)}
