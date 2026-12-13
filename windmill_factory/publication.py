"""Publish only the verified result, using the connected repository's credentials."""

import re
import subprocess

import httpx

from windmill_factory import core

DEFAULT = {"mode": "pull_request", "automatic": True, "draft": True, "target": "main"}


def validate(settings):
    if not isinstance(settings, dict) or settings.keys() - DEFAULT.keys():
        raise ValueError("Ungültige publish-Einstellungen.")
    options = DEFAULT | settings
    if options["mode"] not in ("local", "branch", "pull_request"):
        raise ValueError("publish.mode benötigt local, branch oder pull_request.")
    if any(type(options[k]) is not bool for k in ("automatic", "draft")):
        raise ValueError("publish.automatic und draft benötigen true oder false.")
    target = options["target"]
    if not isinstance(target, str) or not re.fullmatch(r"[\w][\w./-]{0,199}", target) or ".." in target:
        raise ValueError("Ungültiger Zielbranch.")
    return options


def options(run, project):
    if not github_repo(project):
        # Local and other Git servers retain manual branch export.
        mode = "local" if run["flow"].get("publish", {}).get("mode") == "local" else "branch"
        return {"mode": mode, "automatic": False}
    return validate(run["flow"].get("publish", {}))


def github_repo(project):
    match = re.fullmatch(r"https://github\.com/([\w-]+/[\w.-]+)/?", project.get("source", ""))
    return match[1].removesuffix(".git") if match else None


def pull_request(run, project, settings):
    repo = github_repo(project)
    branch = run["branch"]
    target = settings["target"]
    endpoint = f"https://api.github.com/repos/{repo}/pulls"
    headers = {"Authorization": "Bearer " + project["git_token"]}
    with httpx.Client(headers=headers, timeout=20, trust_env=False) as client:
        response = client.get(
            endpoint, params={"head": repo.split("/")[0] + ":" + branch, "base": target, "state": "all"}
        )
        response.raise_for_status()
        existing = response.json()
        if existing:
            pr = existing[0]
        else:
            remote = client.get(f"https://api.github.com/repos/{repo}/git/ref/heads/{branch}")
            remote.raise_for_status()
            if remote.json()["object"]["sha"] != run["sha"]:
                raise ValueError("Der veröffentlichte Branch wurde verändert.")
            summaries = {item["station"]: item["text"] for item in run["messages"]}
            body = [f"Factory-Lauf `{run['id']}` · `{run['sha']}`"]
            for stage, label in (("result", "Ergebnis"), ("verify", "Prüfungen"), ("review", "Review")):
                if summaries.get(stage):
                    body.append(f"## {label}\n\n{summaries[stage][:4000]}")
            title = " ".join(run["task"].split())[:100]
            if run.get("spec_path") and core.git(
                core.mirror(project), "ls-tree", run["sha"], "--", run["spec_path"] + "/proposal.md"
            ):
                proposal = core.git(
                    core.mirror(project), "show", run["sha"] + ":" + run["spec_path"] + "/proposal.md"
                )
                title = proposal.partition("\n")[0].lstrip("# ").strip()[:100] or title
            response = client.post(
                endpoint,
                json={
                    "head": branch,
                    "base": target,
                    "draft": settings["draft"],
                    "title": title,
                    "body": "\n\n".join(body),
                },
            )
            response.raise_for_status()
            pr = response.json()
        if (
            pr["head"]["sha"] != run["sha"]
            or (pr["head"]["repo"] or {}).get("full_name", "").lower() != repo.lower()
        ):
            raise ValueError("Der PR enthält einen anderen Stand.")
        return f"https://github.com/{repo}/pull/{int(pr['number'])}"


def publish(run_id, *, automatic=False):
    with core.LOCK:
        run = core.get("runs", run_id)
        if not run or run["state"] != "completed" or not run["branch"]:
            raise ValueError("Nur abgeschlossene Ergebnisbranches können übertragen werden.")
        project = core.get("projects", run["project_id"])
        settings = options(run, project)
        mode = settings["mode"]
        if mode == "local" or (automatic and not settings["automatic"]) or run.get("pr_url"):
            return core.public_run(run)
        ref = "refs/heads/" + run["branch"]
        try:
            if not run["published"]:
                core.command(
                    [
                        "git",
                        "-C",
                        str(core.mirror(project)),
                        "push",
                        project["source"],
                        run["sha"] + ":" + ref,
                    ],
                    env=core.git_auth_env(project),
                )
                run["published"] = True
                core.put("runs", run_id, run)
            if mode == "pull_request":
                run["pr_url"] = pull_request(run, project, settings)
            run.pop("publish_error", None)
        except (RuntimeError, ValueError, KeyError, httpx.HTTPError, OSError, subprocess.TimeoutExpired):
            run["publish_error"] = (
                "Veröffentlichung fehlgeschlagen. Zielbranch und GitHub-Schreibrechte für "
                "Contents und Pull requests prüfen und am Ergebnis erneut versuchen."
            )
        core.put("runs", run_id, run)
        return core.public_run(run)
