"""Read-only designer views. Execution and editing never consume this cache."""

import hashlib
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import core, project_registry, store
from .factories import public as public_factory


def remote_head(project):
    """Probe only the configured ref. Do not fetch any objects on a cache hit."""
    try:
        source = project_registry.validate_source(project["source"])
        ref = project_registry.validate_ref(project.get("ref", "HEAD"))
        if ref != "HEAD" and not ref.startswith("refs/heads/"):
            ref = "refs/heads/" + ref
        lines = core.command(
            ["git", "-c", "credential.helper=", "-c", "http.followRedirects=false",
             "ls-remote", "--exit-code", "--", source, ref],
            env=core.git_auth_env(project), timeout=8,
        )
        return next((sha for sha, name in (line.split() for line in lines.splitlines()) if name == ref), None)
    except (RuntimeError, ValueError, subprocess.TimeoutExpired):
        return None


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def read(path, key):
    try:
        saved = json.loads(path.read_text())
        if saved["key"] == key and isinstance(saved["view"], dict):
            return saved["view"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def write(path, key, view):
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
            json.dump({"key": key, "view": view}, tmp)
        # Multiple tabs and workers can refresh the same factory.
        Path(tmp.name).replace(path)
    except OSError:
        pass  # The cache is optional, including on read-only deployments.


def views(factories, links, render, *, initial):
    projects = {f["project_id"]: core.get("projects", f["project_id"]) for f in factories if f.get("project_id")}
    inputs = ["explicit-v3", str(core.ROOT), core.CONFIG_PATH.read_text(), core.get("settings", "factory_configuration"),
              core.get("settings", "portfolio_workflow")]
    folder = core.DATA / "designer-views" / digest(store.workspace())
    with ThreadPoolExecutor(max_workers=8) as pool:
        probes = {key: pool.submit(remote_head, project) for key, project in projects.items()
                  if not initial and project and project.get("source")}
        result = []
        for factory in factories:
            link = links.get(factory["id"])
            project = projects.get(factory.get("project_id"))
            if not project or not project.get("source"):
                result.append(render(factory, link))
                continue

            path = folder / digest(factory["id"])
            key = digest([inputs, factory, project, link])
            head = project["sha"] if initial else probes[project["id"]].result()
            same = head == project["sha"]
            view = read(path, key) if same or not head else None
            if view is None:
                # A changed branch takes the normal fetch and contract validation path.
                from .process_files import MissingBlueprint

                try:
                    view = render(factory, link, mirrored=same or not head)
                except MissingBlueprint:
                    continue
                except ValueError as error:
                    # An invalid project must neither hide its neighbours nor run a cached line.
                    result.append({
                        **public_factory(factory), "contract_error": str(error),
                        "effective": {"stations": {}}, "configuration": {"stations": {}},
                        "commands": [], "station_commands": {}, "integration_line": None,
                    })
                    continue
                updated = core.get("projects", project["id"])
                if not view.get("contract_error") and updated:
                    write(path, digest([inputs, factory, updated, link]), view)
            if not head:
                view["contract_error"] = "Git is unreachable. Showing the last known revision."
            result.append(view)
    return result
