"""Private, content-addressed snapshots. A project can never select a storage endpoint."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import core


def settings():
    file = core.DATA / "artifact-stores.json"
    return json.loads(file.read_text()) if file.is_file() else {}


def github_owner(project):
    source = project.get("catalog_source") or project.get("source", "")
    match = re.fullmatch(r"https://github[.]com/([a-zA-Z0-9-]+)/[^/]+", source, re.I)
    return match[1].lower() if match else None


def select(factory, project):
    config = settings()
    fallback = config.get("owners", {}).get(github_owner(project), config.get("default", "local"))
    return config.get("factories", {}).get(factory, fallback)


def backend(name):
    if name == "local":
        return Local()
    spec = settings().get("stores", {}).get(name)
    if isinstance(spec, dict) and spec.get("type") == "github":
        return Local()  # Private staging until the human approves these exact bytes.
    if not isinstance(spec, dict) or spec.get("type") != "git":
        raise ValueError("Unknown private artifact store.")
    return PrivateGit(Path(spec["repository"]))


def destination(name):
    if name == "local":
        return None
    spec = settings().get("stores", {}).get(name)
    if not spec:
        raise ValueError("Missing selected artifact store.")
    return spec if spec.get("type") == "github" else None


def publish(run):
    from . import github_artifacts
    snapshot = run["plan_snapshot"]
    spec = destination(snapshot["store"])
    if snapshot.get("destination") != spec:
        raise ValueError("The private artifact destination has changed.")
    if spec and snapshot["files"]:
        run["artifact_url"] = github_artifacts.archive(run, spec, read(snapshot))


def checksum(data):
    return hashlib.sha256(data).hexdigest()


class Local:
    def write(self, key, data):
        file = core.DATA / "plan-snapshots" / key
        file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=file.parent, delete=False) as stream:
            stream.write(data)
        try:
            os.link(stream.name, file)
        except FileExistsError:
            if file.read_bytes() != data:
                raise ValueError("Conflicting private snapshot.")
        finally:
            os.unlink(stream.name)

    def read(self, key):
        return (core.DATA / "plan-snapshots" / key).read_bytes()


class PrivateGit:
    """An operator-provisioned bare repository on the shared volume. No remote operations."""

    def __init__(self, repo):
        if (not repo.is_absolute() or repo.resolve() != repo or not repo.is_dir()
                or repo.is_relative_to((core.DATA / "repositories").resolve())
                or core.git(repo, "rev-parse", "--is-bare-repository") != "true"):
            raise ValueError("Configure a separate private bare Git repository.")
        self.repo = repo

    def write(self, key, data):
        blob = subprocess.check_output(["git", "-C", str(self.repo), "hash-object", "-w", "--stdin"],
                                       input=data).decode().strip()
        core.git(self.repo, "update-ref", "refs/factory/snapshots/" + key, blob)

    def read(self, key):
        return subprocess.check_output(["git", "-C", str(self.repo), "cat-file", "blob",
                                        "refs/factory/snapshots/" + key], stderr=subprocess.DEVNULL)


def save(run, visit, documents):
    data = json.dumps({"run": run["id"], "visit": visit, "files": documents}, sort_keys=True).encode()
    key = checksum(data)
    store = run["artifact_store"]
    backend(store).write(key, data)
    return {"store": store, "revision": key, "files": sorted(documents), "destination": destination(store)}


def read(snapshot):
    key = snapshot["revision"]
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid snapshot ID.")
    try:
        data = backend(snapshot["store"]).read(key)
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        raise ValueError("Private planning snapshot unavailable.") from error
    if checksum(data) != key:
        raise ValueError("Private planning snapshot changed.")
    return json.loads(data)["files"]
