"""Import the projects.yaml catalog without cloning or executing its project repositories."""

import hashlib
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from windmill_factory import core, factories, store
from .catalog_edit import https


MAX_BYTES = 262144
REFRESH_SECONDS = 60


def source_key(source):
    value = source.strip().rstrip("/")
    return value.removesuffix(".git")


def validate_source(source):
    if not isinstance(source, str) or not source.strip():
        raise ValueError("Bitte eine Git-Adresse oder einen absoluten Repository-Pfad angeben.")
    source = source.strip()
    if source.startswith("https://"):
        core.validate_url(source)
    elif not Path(source).is_absolute() or not (Path(source) / ".git").exists():
        raise ValueError("Eine HTTPS-Git-Adresse oder einen absoluten Repository-Pfad angeben.")
    return source


def validate_ref(ref):
    if not isinstance(ref, str) or not ref.strip() or ref.startswith("-") or any(c.isspace() for c in ref):
        raise ValueError("Bitte einen gültigen Ausgangsbranch angeben.")
    return ref.strip()


def parse_projects(content):
    if len(content.encode()) > MAX_BYTES:
        raise ValueError("projects.yaml darf höchstens 256 KiB groß sein.")
    try:
        document = yaml.safe_load(content)
    except yaml.YAMLError:
        raise ValueError("projects.yaml enthält kein gültiges YAML.") from None
    entries = document.get("projects") if isinstance(document, dict) else None
    if not isinstance(entries, list) or len(entries) > 100:
        raise ValueError("projects.yaml benötigt eine Liste projects mit höchstens 100 Projekten.")
    projects, names, repositories = [], set(), set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Jedes Projekt benötigt name und repo.")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 80:
            raise ValueError("Jedes Projekt benötigt einen Namen mit höchstens 80 Zeichen.")
        name = name.strip()
        source = validate_source(https(entry.get("repo")))
        ref = validate_ref(entry.get("ref", "HEAD"))
        key = (source_key(source), ref)
        if name.casefold() in names or key in repositories:
            raise ValueError("Projektnamen und Repository-/Branch-Kombinationen müssen eindeutig sein.")
        names.add(name.casefold())
        repositories.add(key)
        projects.append({"name": name, "source": source, "ref": ref})
    return projects


def read_projects(connection):
    target = core.DATA / "registry" / hashlib.sha256(connection["source"].encode()).hexdigest()
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        core.command(["git", "init", "--bare", str(target)])
    try:
        core.command(
            [
                "git",
                "-c",
                "credential.helper=",
                "-c",
                "http.followRedirects=false",
                "-C",
                str(target),
                "fetch",
                "--depth",
                "1",
                "--no-tags",
                "--",
                connection["source"],
                connection["ref"],
            ],
            env=core.git_auth_env(connection),
        )
        sha = core.git(target, "rev-parse", "FETCH_HEAD^{commit}")
        size = int(core.git(target, "cat-file", "-s", sha + ":projects.yaml"))
        if size > MAX_BYTES:
            raise ValueError("projects.yaml darf höchstens 256 KiB groß sein.")
        content = core.git(target, "show", sha + ":projects.yaml")
    except (RuntimeError, subprocess.TimeoutExpired):
        raise ValueError(
            "Projektverzeichnis konnte nicht gelesen werden. Git-Adresse, Branch, Zugriff und projects.yaml prüfen."
        ) from None
    return sha, parse_projects(content)


def public(value=None):
    value = value if value is not None else core.get("settings", "project_registry")
    if not value:
        return {"connected": False}
    return {
        "connected": True,
        **{key: value.get(key) for key in ("source", "ref", "sha", "synced_at", "last_attempt", "error")},
        "project_count": len(value.get("projects", [])),
        "has_git_token": bool(value.get("git_token")),
    }


def apply_projects(connection, projects):
    """Keep factory identities/configuration and historical runs when the catalog changes."""
    all_factories = core.all_items("factories")
    connected = {p["id"]: p for p in core.all_items("projects")}
    selected = set()
    for project in projects:
        key = (source_key(project["source"]), project["ref"])
        match = next(
            (
                f
                for f in all_factories
                if f["id"] not in selected
                and f.get("registry")
                and (source_key(f["registry"]["source"]), f["registry"]["ref"]) == key
            ),
            None,
        )
        if match is None:
            match = next(
                (
                    f
                    for f in all_factories
                    if f["id"] not in selected
                    and f.get("project_id") in connected
                    and (
                        source_key(connected[f["project_id"]]["source"]),
                        connected[f["project_id"]].get("ref", "HEAD"),
                    )
                    == key
                ),
                None,
            )
        imported = match.get("registry", {}).get("imported", False) if match else False
        if match is None:
            created = factories.create(project["name"])
            match = factories.require(created["id"])
            all_factories.append(match)
            imported = True
        previous = match.get("registry")
        if previous and match["name"] == previous["name"]:
            match["name"] = project["name"]
        match["registry"] = {**project, "active": True, "catalog": connection["source"], "imported": imported}
        selected.add(match["id"])
        project["factory_id"] = match["id"]
        core.put("factories", match["id"], match)
    for factory in all_factories:
        if factory.get("registry") and factory["id"] not in selected and factory["registry"]["active"]:
            factory["registry"]["active"] = False
            core.put("factories", factory["id"], factory)


def save(source, ref="HEAD", git_token="", clear_git_token=False):
    if (core.DATA / "portfolio.json").exists():
        raise ValueError("Das lokale Portfolio verwaltet bereits die projects.yaml.")
    source, ref = validate_source(source), validate_ref(ref)
    with store.FileLock(core.DATA / "project-registry.lock"):
        store.invalidate()
        previous = core.get("settings", "project_registry") or {}
        if (
            not git_token
            and not clear_git_token
            and source_key(source) == source_key(previous.get("source", ""))
        ):
            git_token = previous.get("git_token", "")
        connection = {"source": source, "ref": ref, "git_token": "" if clear_git_token else git_token}
        sha, projects = read_projects(connection)
        with core.LOCK:
            store.invalidate()
            apply_projects(connection, projects)
            value = {
                **connection,
                "projects": projects,
                "sha": sha,
                "synced_at": time.time(),
                "last_attempt": time.time(),
                "error": None,
            }
            core.put("settings", "project_registry", value)
        return public(value)


def sync(force=False):
    with store.FileLock(core.DATA / "project-registry.lock"):
        store.invalidate()
        value = core.get("settings", "project_registry")
        if not value or (not force and time.time() - value.get("last_attempt", 0) < REFRESH_SECONDS):
            return public(value)
        value["last_attempt"] = time.time()
        try:
            sha, projects = read_projects(value)
        except ValueError as error:
            value["error"] = str(error)
        else:
            with core.LOCK:
                store.invalidate()
                apply_projects(value, projects)
            value.update(projects=projects, sha=sha, synced_at=time.time(), error=None)
        core.put("settings", "project_registry", value)
        return public(value)


def project_token(factory_id, source):
    """Reuse a saved access token only for the intended repository/origin."""
    factory = core.get("factories", factory_id) if factory_id else None
    if not factory:
        return ""
    project = core.get("projects", factory.get("project_id"))
    if project and source_key(project["source"]) == source_key(source):
        return project.get("git_token", "")
    entry = factory.get("registry")
    catalog = core.get("settings", "project_registry")
    if not entry or not catalog or not entry["active"] or source_key(entry["source"]) != source_key(source):
        return ""
    origin, target = urlsplit(catalog["source"]), urlsplit(source)
    if origin.scheme == target.scheme == "https" and (origin.hostname, origin.port or 443) == (
        target.hostname,
        target.port or 443,
    ):
        return catalog.get("git_token", "")
    return ""
