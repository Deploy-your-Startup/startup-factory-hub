"""Owner-side registry bridge for the Compose portfolio, which has no host checkout mounted."""

import hashlib
import os
import re
import tempfile
import time
import uuid
from pathlib import Path

import yaml

from .catalog_edit import edit, https
from .portfolio_storage import read, save


def change(data, entry, remove, archive):
    queue = data / "catalog"
    key = uuid.uuid4().hex + ".json"
    request, result = queue / "requests" / key, queue / "results" / key
    save(request, {"entry": entry, "remove": remove, "archive": archive, "expires": time.time() + 10})
    try:
        for _ in range(150):
            response = read(result)
            if response:
                if "error" in response:
                    raise ValueError(response["error"])
                return response["original"]
            time.sleep(0.1)
        raise ValueError("The local portfolio worker is not responding. Please check the worker and projects.yaml.")
    finally:
        request.unlink(missing_ok=True)
        result.unlink(missing_ok=True)


def publish(hub, data, text):
    from pilot.playbook import portfolio

    catalog = portfolio(hub, (Path(__file__).resolve().parents[1] / "pilot/portfolio.yaml").read_bytes())
    if (hub / "projects.yaml").read_text() != text:
        raise ValueError("The project registry was changed at the same time.")
    save(data / "portfolio.json", catalog)


def fingerprint(repo):
    return hashlib.sha256(https(repo).removesuffix(".git").encode()).hexdigest()


def process(hub, data, request):
    path = hub / "projects.yaml"
    if path.is_symlink() or request["expires"] < time.time():
        raise ValueError("The registry is unavailable or the order has expired.")
    text = path.read_text()
    entry = request["entry"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}", entry["name"]):
        raise ValueError("The project name must be a valid repository name.")
    if request["remove"]:
        row = next((r for r in yaml.safe_load(text)["projects"] if r["name"] == entry["name"]), None)
        if not row or fingerprint(row["repo"]) != entry["repo_hash"]:
            raise ValueError("The project has changed. Please reload.")
        entry = row
    elif "archive" in entry:
        if not re.fullmatch("[0-9a-f]{32}", entry["archive"]):
            raise ValueError("Invalid archive.")
        entry = read(hub / ".factory-hub/catalog" / (entry["archive"] + ".json"))
    elif set(entry) - {"name", "repo", "ref"} or not re.fullmatch(
        r"https://github\.com/[\w.-]+/[\w.-]+", https(entry["repo"]), re.ASCII
    ):
        raise ValueError("The local portfolio needs a GitHub repository.")
    updated, original = edit(text, entry, request["remove"])
    if request["remove"]:
        if request.get("archive"):
            key = uuid.uuid4().hex
            save(hub / ".factory-hub/catalog" / (key + ".json"), original)
            original = {"name": original["name"], "archive": key}
        else:
            original = None
    if updated != text:
        replace(path, text, updated)
    try:
        publish(hub, data, updated)
    except Exception:
        if updated != text:
            replace(path, updated, text)
        raise
    return original


def replace(path, expected, updated):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as pending:
        pending.write(updated)
    try:
        os.chmod(pending.name, path.stat().st_mode & 0o777)
        if path.read_text() != expected:
            raise ValueError("The project registry was changed at the same time.")
        os.replace(pending.name, path)
    finally:
        if os.path.exists(pending.name):
            os.unlink(pending.name)


def serve(hub, data):
    queue = data / "catalog"
    last = None
    while True:
        try:
            text = (hub / "projects.yaml").read_text()
            if text != last:
                publish(hub, data, text)
                last = text
            for path in (queue / "requests").glob("*.json"):
                try:
                    response = {"original": process(hub, data, read(path))}
                except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError):
                    response = {
                        "error": "projects.yaml was not changed. Check the project name, GitHub address and portfolio."
                    }
                save(queue / "results" / path.name, response)
                path.unlink(missing_ok=True)
        except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError):
            last = None
        time.sleep(1)
