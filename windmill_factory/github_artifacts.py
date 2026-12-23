"""Publish only the approved snapshot. Keep drafts on the shared private volume."""
import re
from urllib.parse import quote

import httpx

from . import core


def check_target(client, spec):
    repo = spec["repository"]
    if not re.fullmatch(r"[a-zA-Z0-9-]+/factory-artifacts", repo):
        raise ValueError("Invalid artifact repository.")
    response = client.get("https://api.github.com/repos/" + repo)
    if response.status_code != 200:
        raise ValueError("Grant the Factory token access to the private artifact repository.")
    meta = response.json()
    if (meta["full_name"].lower() != repo.lower() or meta["id"] != spec["id"]
            or meta.get("visibility") != "private" or not meta.get("permissions", {}).get("push")
            or meta.get("archived") or meta.get("fork")):
        raise ValueError("Expected the configured private, writable artifact repository.")
    return meta["default_branch"]


def client(token):
    return httpx.Client(headers={"Authorization": "Bearer " + token}, timeout=20, trust_env=False)


def archive(run, spec, documents):
    repo = spec["repository"]
    from .artifact_store import github_owner
    project = core.get("projects", run["project_id"])
    if github_owner(project) != repo.split("/")[0].lower():
        raise ValueError("The project and artifact repository must share a GitHub owner.")
    source = project.get("catalog_source") or project.get("source", "")
    if source.removesuffix(".git").casefold() == ("https://github.com/" + repo).casefold():
        raise ValueError("The startup cannot double as the artifact repository.")
    key = run["plan_snapshot"]["revision"]
    directory = f"runs/{run['id']}/{key}"
    account = core.get("artifact_accounts", str(spec["id"]))
    if not account or account.get("repository") != repo:
        raise ValueError("Configure artifact access in Factory onboarding.")
    token = (core.get("projects", account["project"]) if account.get("project") else account)["git_token"]
    with client(token) as api:
        def request(method, path, **kwargs):
            result = api.request(method, f"https://api.github.com/repos/{repo}/git/{path}", **kwargs)
            if result.is_error or result.is_redirect:
                raise ValueError("Private artifact write failed. Verify Contents write access and retry.")
            return result.json()

        branch = quote(check_target(api, spec), safe="/")
        head = request("GET", "ref/heads/" + branch)["object"]["sha"]
        base = request("GET", "commits/" + head)["tree"]["sha"]
        items = [{"path": directory + "/" + name, "mode": "100644", "type": "blob", "content": body}
                 for name, body in documents.items()]
        tree = request("POST", "trees", json={"base_tree": base, "tree": items})["sha"]
        commit = head
        if tree != base:
            commit = request("POST", "commits", json={
                "message": f"Save approved plan for {run['id']}", "tree": tree, "parents": [head]})["sha"]
            request("PATCH", "refs/heads/" + branch, json={"sha": commit, "force": False})
    return f"https://github.com/{repo}/tree/{commit}/{directory}"


def configure(spec, tokens, token_for):
    """Reuse an authorized Windmill project credential. A CLI login never reaches a job."""
    import json
    import os
    from tempfile import NamedTemporaryFile
    from . import artifact_store

    config = artifact_store.settings()
    if not spec:
        return
    kind = spec.get("type")
    if kind == "local":
        if config.get("default", "local") != "local" or config.get("owners"):
            raise ValueError("Existing artifact storage differs. Keep the saved store.")
        return
    if (kind != "github" or set(spec) != {"type", "repository", "id"}
            or type(spec["id"]) is not int or not re.fullmatch(r"[a-zA-Z0-9-]+/factory-artifacts", spec["repository"])):
        raise ValueError("Invalid artifact store.")
    name = "github-" + str(spec["id"])
    owner = spec["repository"].split("/")[0].lower()
    if (config.get("owners", {}).get(owner, name) != name or config.get("stores", {}).get(name, spec) != spec):
        raise ValueError("Existing artifact storage differs. Keep the saved store.")
    repo = spec["repository"]
    evidence = core.DATA / "review-evidence.json"
    images = json.loads(evidence.read_text()) if evidence.exists() else {}
    if repo.lower() in {str(name).lower() for name in (images.get("evidence_repo"), *images.get("projects", {}).values())}:
        raise ValueError("Keep screenshot and planning repositories separate.")
    projects = core.all_items("projects")
    existing = core.get("artifact_accounts", str(spec["id"])) or {}
    candidates = []
    if existing.get("repository") == repo and existing.get("git_token"):
        candidates.append((existing["git_token"], existing))
    for project in projects:
        source = (project.get("catalog_source") or project["source"]).removesuffix(".git").lower()
        if source == "https://github.com/" + repo.lower():
            raise ValueError("The startup cannot double as the artifact repository.")
        if source.startswith("https://github.com/" + owner.lower() + "/") and project.get("git_token"):
            candidates.append((project["git_token"], {"repository": repo, "project": project["id"]}))
    checked = set()
    for token, account in candidates:
        if token in checked:
            continue
        checked.add(token)
        try:
            with client(token) as api:
                check_target(api, spec)
            break
        except ValueError:
            continue
    else:
        print(f"Include {repo} in the Factory token's repository selection with Contents write access.")
        token = token_for(owner, tokens)
        with client(token) as api:
            check_target(api, spec)
        account = {"repository": repo, "git_token": token}
    core.put("artifact_accounts", str(spec["id"]), account)
    config.setdefault("stores", {})[name] = spec
    config.setdefault("owners", {})[owner] = name
    with NamedTemporaryFile(mode="w", dir=core.DATA, delete=False) as pending:
        json.dump(config, pending)
    os.replace(pending.name, core.DATA / "artifact-stores.json")
