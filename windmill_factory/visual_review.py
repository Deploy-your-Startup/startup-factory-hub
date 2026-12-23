"""Bind visual check outputs to a delivery and link private, immutable images on its PR."""

import base64
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

from . import core, visual_evidence, visual_scenes


def configured(harness):
    return [(name, harness["actions"][name]["evidence"]) for name in harness.get("selected", [])
            if "evidence" in harness["actions"][name]]


def hashes(images):
    return {path: hashlib.sha256(data).hexdigest() for path, data in images.items()}


def retain(root, harness, checks):
    """Only keep validated bytes from the exact successful action, outside Git."""
    records = {record["action"]: record for record in checks}
    for action, spec in configured(harness):
        if "ai" in spec:
            scenes, spec = visual_scenes.read(Path(root), spec["ai"])
            if scenes != records[action].get("scenes"):
                raise ValueError("Scene manifest changed after verification")
            if spec is None:
                return None
        images = visual_evidence.collect(Path(root), spec)
        digests = hashes(images)
        if records[action].get("screenshots") != digests:
            raise ValueError("Screenshot outputs were changed after the check.")
        folder = core.DATA / "review-images"
        folder.mkdir(mode=0o700, exist_ok=True)
        for name, data in images.items():
            dest = folder / digests[name]
            if not dest.exists():
                with dest.open("xb") as file:
                    file.write(data)
        return digests
    return None


def evidence_repo(project=""):
    """A project can keep its images with its own organization instead of the portfolio's storage."""
    settings = core.DATA / "review-evidence.json"
    if not settings.is_file():
        raise ValueError("No private evidence repository is set up.")
    stored = json.loads(settings.read_text())
    repo = stored.get("projects", {}).get(project.lower()) or stored.get("evidence_repo")
    if not isinstance(repo, str) or not re.fullmatch(r"[a-zA-Z0-9][\w.-]*/[a-zA-Z0-9][\w.-]*", repo, re.ASCII):
        raise ValueError("Invalid evidence repository.")
    return repo


def images_for(run):
    selected = configured(run.get("harness", {"selected": []}))
    if len(selected) != 1:
        raise ValueError("No unambiguous image check for this handoff.")
    _, spec = selected[0]
    if "ai" in spec:
        spec = visual_scenes.resolve(spec["ai"], run["delivery"].get("scenes"))
        if spec is None:
            if run["delivery"].get("screenshots"):
                raise ValueError("Unexpected screenshots for nonvisual change")
            return None, {}
    visual_evidence.validate(spec)
    images = {}
    manifest = run["delivery"].get("screenshots", {})
    for pair in spec["screenshots"]:
        for side in ("before", "after"):
            digest = manifest.get(pair[side])
            if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("Screenshot evidence is missing.")
            file = core.DATA / "review-images" / digest
            if file.is_symlink() or not file.is_file() or file.stat().st_size > 5 * 1024**2:
                raise ValueError("Screenshot not available.")
            data = file.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError("The screenshot does not match the check.")
            images[f"{pair['id']}-{side}.png"] = data
    return spec, images


def attach(client, headers, repo, pr, run):
    bundle = images_for(run)
    spec, images = bundle
    if spec is None:
        return
    target = evidence_repo(repo)
    if target.lower() == repo.lower():
        raise ValueError("The image storage must be separate from the project.")
    sha = run["delivery"]["sha"]
    number = int(pr["number"])
    marker = f"## Visual review\nVerified commit `{sha}`"
    api = "https://api.github.com/repos/"

    def request(method, path, **kwargs):
        response = client.request(method, api + path, headers=headers, **kwargs)
        response.raise_for_status()
        return response.json()

    def current():
        fresh = request("GET", f"{repo}/pulls/{number}")
        if (fresh["state"] != "open" or fresh["head"]["sha"] != sha
                or (fresh["head"]["repo"] or {}).get("full_name", "").lower() != repo.lower()):
            raise ValueError("The PR contains a different revision.")
        return fresh.get("body") or ""

    if marker in current():
        return
    metadata = request("GET", target)
    if metadata.get("visibility") != "private" or metadata["full_name"].lower() != target.lower():
        raise ValueError("The image storage must be private.")
    branch = quote(metadata["default_branch"], safe="/")
    parent = request("GET", f"{target}/git/ref/heads/{branch}")["object"]["sha"]
    tree = request("GET", f"{target}/git/commits/{parent}")["tree"]["sha"]
    folder = f"{repo}/{number}/{sha}"
    items = []
    for name, data in images.items():
        blob = request("POST", f"{target}/git/blobs",
                       json={"content": base64.b64encode(data).decode(), "encoding": "base64"})
        items.append({"path": f"{folder}/{name}", "mode": "100644", "type": "blob", "sha": blob["sha"]})
    updated = request("POST", f"{target}/git/trees", json={"base_tree": tree, "tree": items})["sha"]
    commit = parent
    if tree != updated:
        commit = request("POST", f"{target}/git/commits", json={
            "message": f"Add review images for {repo}#{number} at {sha}", "tree": updated, "parents": [parent]
        })["sha"]
        request("PATCH", f"{target}/git/refs/heads/{branch}", json={"sha": commit, "force": False})
    lines = [marker, ""]
    for pair in spec["screenshots"]:
        title = re.sub(r"([^\w .-])", r"\\\1", pair["title"])
        url = f"https://github.com/{target}/blob/{commit}/{folder}/{pair['id']}"
        lines.extend([f"### {title}", "", "| Before | After |", "| --- | --- |",
                      f"| ![Before]({url}-before.png?raw=true) | ![After]({url}-after.png?raw=true) |", ""])
    body = current()
    if marker not in body:
        request("PATCH", f"{repo}/pulls/{number}", json={"body": body.rstrip() + "\n\n" + "\n".join(lines)})


def review_input(harness, evidence):
    """Only opt-in, verified action output may leave the Hub for model review."""
    actions = [key for key, _ in configured(harness) if harness["actions"][key].get("review_images")]
    delivery = evidence.get("delivery") or {}
    if not actions or not delivery:
        return {}
    from .verification import require_passing

    checks = require_passing(evidence, harness, delivery["sha"])
    check = next(c for c in checks if c["action"] == actions[0])
    if check.get("screenshots") != delivery.get("screenshots", {}) or check.get("scenes") != delivery.get("scenes"):
        raise ValueError("The image evidence does not match the checked revision.")
    return images_for({"harness": harness, "delivery": delivery})[1]
