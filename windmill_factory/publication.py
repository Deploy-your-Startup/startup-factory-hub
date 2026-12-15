"""Publish only the verified result, using the connected repository's credentials."""

import re
import subprocess
from string import Template

import yaml

import httpx

from windmill_factory import core, result_routes

DEFAULT = yaml.safe_load(core.CONFIG_PATH.read_text())["publish"]


def validate(settings):
    if not isinstance(settings, dict) or settings.keys() - DEFAULT.keys():
        raise ValueError("Ungültige publish-Einstellungen.")
    options = DEFAULT | settings
    if options["mode"] not in ("none", "local", "branch", "pull_request"):
        raise ValueError("publish.mode benötigt none, local, branch oder pull_request.")
    if any(type(options[k]) is not bool for k in ("automatic", "draft")):
        raise ValueError("publish.automatic und draft benötigen true oder false.")
    if options["planning_documents"] not in ("internal", "include"):
        raise ValueError("planning_documents benötigt internal oder include.")
    for key in ("branch_prefix", "commit_prefix", "notes_resource", "body"):
        if not isinstance(options[key], str) or len(options[key]) > 8000:
            raise ValueError("Ungültiges publish." + key)
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_/-]{0,80}", options["branch_prefix"])
        or "//" in options["branch_prefix"]
    ):
        raise ValueError("Ungültiges Branch-Präfix.")
    if not options["body"].strip():
        raise ValueError("Leere PR-Beschreibung.")
    if any(c in options["commit_prefix"] for c in "\r\n\0"):
        raise ValueError("Ungültiges Commit-Präfix.")
    try:
        Template(options["body"]).substitute(
            dict.fromkeys(("title", "summary", "checks", "notes", "run_id", "files", "sha"), "")
        )
    except (ValueError, KeyError) as error:
        raise ValueError("Ungültige Variable in publish.body.") from error
    target = options["target"]
    if not isinstance(target, str) or not re.fullmatch(r"[\w][\w./-]{0,199}", target) or ".." in target:
        raise ValueError("Ungültiger Zielbranch.")
    return options


def options(run, project):
    policy = validate(run["flow"].get("publish", {}))
    if policy["mode"] in ("none", "local"):
        policy["automatic"] = False
    elif not github_repo(project):
        policy.update(mode="branch", automatic=False)
    return policy


def description(run, settings):
    result = run["delivery"]
    body = (
        Template(settings["body"])
        .substitute(
            title=result["title"],
            summary=result["summary"],
            files=result["files"],
            checks="\n".join(f"- `{action}` passed" for action in result["checks"]),
            notes=run["harness"].get("delivery_notes", ""),
            run_id=run["id"],
            sha=result["sha"],
        )
        .strip()
    )

    if run.get("run_inputs"):
        body += "\n\n## Integrated results\n\n" + "\n".join(
            f"- Factory run `{source['run_id']}` · `{source['sha']}`" for source in run["run_inputs"]
        )
    return body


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
            if pr.get("state") == "closed" and not pr.get("merged_at"):
                raise ValueError("Pull Request wurde geschlossen.")
        else:
            remote = client.get(f"https://api.github.com/repos/{repo}/git/ref/heads/{branch}")
            remote.raise_for_status()
            if remote.json()["object"]["sha"] != run["delivery"]["sha"]:
                raise ValueError("Der veröffentlichte Branch wurde verändert.")
            title = run["delivery"]["title"]
            body = description(run, settings)
            response = client.post(
                endpoint,
                json={
                    "head": branch,
                    "base": target,
                    "draft": settings["draft"],
                    "title": title,
                    "body": body,
                },
            )
            response.raise_for_status()
            pr = response.json()
        if (
            pr["head"]["sha"] != run["delivery"]["sha"]
            or (pr["head"]["repo"] or {}).get("full_name", "").lower() != repo.lower()
        ):
            raise ValueError("Der PR enthält einen anderen Stand.")
        from . import visual_review

        if run["delivery"].get("screenshots") or visual_review.configured(run.get("harness", {})):
            visual_review.attach(client, headers, repo, pr, run)
        return f"https://github.com/{repo}/pull/{int(pr['number'])}"


def publish(run_id, *, automatic=False):
    with core.LOCK:
        run = core.get("runs", run_id)
        if not run or run["state"] != "completed" or not run["branch"]:
            raise ValueError("Nur abgeschlossene Ergebnisbranches können übertragen werden.")
        routed = result_routes.configured(run["flow"]) or "workflow_route" in run
        if routed and run.get("release_decision", {}).get("target") != "complete":
            raise ValueError("Die Übergabeprüfung hat keine Einzelveröffentlichung freigegeben.")
        project = core.get("projects", run["project_id"])
        settings = options(run, project)
        mode = settings["mode"]
        if mode in ("local", "none") or (automatic and not settings["automatic"]) or run.get("pr_url"):
            return core.public_run(run)
        if not run.get("delivery"):
            raise ValueError("Für diesen älteren Lauf bitte einen neuen Prüfversuch starten.")
        ref = "refs/heads/" + run["branch"]
        try:
            if run.get("run_inputs") or routed:
                target = "refs/heads/" + settings["target"]
                actual = core.command(
                    ["git", "ls-remote", "--refs", project["source"], target], env=core.git_auth_env(project)
                )
                if actual.split() != [run["base_sha"], target]:
                    run["publish_error"] = "Der Zielbranch hat sich geändert. Den Stand erneut prüfen."
                    core.put("runs", run_id, run)
                    return core.public_run(run)
            if not run["published"]:
                core.command(
                    [
                        "git",
                        "-C",
                        str(core.mirror(project)),
                        "push",
                        project["source"],
                        run["delivery"]["sha"] + ":" + ref,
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
                "PR oder Bildnachweise fehlen. Private Bildablage und Schreibrechte prüfen und erneut veröffentlichen."
                if run["delivery"].get("screenshots") else
                "Veröffentlichung fehlgeschlagen. Zielbranch und GitHub-Schreibrechte für "
                "Contents und Pull requests prüfen und am Ergebnis erneut versuchen."
            )
        core.put("runs", run_id, run)
        return core.public_run(run)
