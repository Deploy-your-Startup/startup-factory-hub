"""Coordinate the catalog write with Factory Hub records under the registry and state locks."""

import time
import uuid
from contextlib import contextmanager

from . import coach, core, factories, local_catalog, portfolio_runs, registry_git, store
from .catalog_edit import identity
from .portfolio_storage import read


@contextmanager
def locked():
    with store.FileLock(core.DATA / "project-registry.lock"), core.LOCK:
        yield


def portfolio():
    return read(core.DATA / "portfolio.json")


def project_entry(project):
    entry = {"name": project["name"], "repo": project["source"]}
    if project.get("ref", "HEAD") != "HEAD":
        entry["ref"] = project["ref"]
    return entry


def write(entry, remove=False, archive=False):
    connection = core.get("settings", "project_registry")
    if portfolio() is not None:
        if connection:
            raise ValueError("Zwei Projektverzeichnisse aktiv. Bitte zuerst die Zuordnung klären.")
        return local_catalog.change(core.DATA, entry, remove, archive)
    if not connection:
        raise ValueError("Bitte zuerst ein Projektverzeichnis verbinden.")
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
        raise ValueError("Diese Fabrik gehört bereits zu einem anderen Repository oder Branch.")
    for other in core.all_items("factories"):
        if other["id"] == factory["id"]:
            continue
        target = other.get("registry") or core.get("projects", other.get("project_id"))
        if target and identity(project_entry(target)) == identity(entry):
            raise ValueError("Repository ist bereits registriert. Bitte die vorhandene Fabrik öffnen.")
    if old:
        entry["name"] = old["name"]
        project["name"] = old["name"]
    if not old or not old.get("active") or old["catalog"] != catalog_id():
        write(entry)
    factory["registry"] = {
        "name": entry["name"],
        "source": project["source"],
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
        raise ValueError("Bitte einen Namen angeben.")
    with locked():
        factory = factories.require(factory_id) if factory_id else {"id": uuid.uuid4().hex[:12]}
        if project_id != factory.get("project_id"):
            project = core.get("projects", project_id)
            if not project:
                raise ValueError("Bitte ein Repository wählen.")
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
                raise ValueError("Archiv nicht gefunden.")
            if core.get("factories", key):
                raise ValueError("Diese Fabrik ist bereits aktiv.")
            if archived["entry"]:
                if any(
                    (f.get("registry") or {}).get("name") == archived["entry"]["name"]
                    for f in core.all_items("factories")
                ):
                    raise ValueError("Dieses Projekt ist bereits aktiv.")
                if archived["catalog"] != catalog_id():
                    raise ValueError("Bitte das ursprüngliche Projektverzeichnis verbinden.")
                write(archived["entry"])
            if archived["factory"]:
                core.put("factories", key, archived["factory"])
            store.delete("archives", key)
            return {"restored": key}

        halls = (portfolio() or {}).get("halls", [])
        factory = None if key.startswith("portfolio:") else factories.require(key)
        if not name or name != (factory["name"] if factory else key.removeprefix("portfolio:")):
            raise ValueError("Bitte den aktuellen Fabriknamen bestätigen.")
        target = (factory or {}).get("registry") or core.get("projects", (factory or {}).get("project_id"))
        hall_name = target["name"] if target else name
        hall = next((h for h in halls if h["name"] == hall_name), None) if target or not factory else None
        if not factory and not hall:
            raise ValueError("Fabrik nicht gefunden.")
        if hall:
            if not hall.get("repo_hash") or (
                target and local_catalog.fingerprint(target["source"]) != hall["repo_hash"]
            ):
                raise ValueError("Portfolio-Zuordnung prüfen und Portfolio-Worker aktualisieren.")
            if (portfolio_runs.latest(hall) or {}).get("outcome") == "running":
                raise ValueError("Bitte zuerst die Portfoliolinie beenden.")
        runs = [r for r in core.all_items("runs") if factories.for_run(r) == key]
        if any(r["state"] not in {"completed", "stopped"} for r in runs):
            raise ValueError("Bitte zuerst alle offenen Läufe beenden.")
        for other in core.all_items("factories"):
            if other["id"] == key:
                continue
            linked = other.get("registry") or core.get("projects", other.get("project_id"))
            if linked and (
                (hall and linked["name"] == hall_name)
                or (target and identity(project_entry(linked)) == identity(project_entry(target)))
            ):
                raise ValueError("Weitere Fabrik für dieses Repository vorhanden. Zuordnung prüfen.")
        entry = None
        if hall:
            entry = write({"name": hall_name, "repo_hash": hall["repo_hash"]}, True, op == "archive")
        elif factory.get("registry", {}).get("active"):
            if target["catalog"] != catalog_id():
                raise ValueError("Bitte das ursprüngliche Projektverzeichnis verbinden.")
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
