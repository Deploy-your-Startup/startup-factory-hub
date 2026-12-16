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
        raise ValueError("Invalid publish settings.")
    options = DEFAULT | settings
    if options["mode"] not in ("none", "local", "branch", "pull_request"):
        raise ValueError("publish.mode needs none, local, branch or pull_request.")
    if any(type(options[k]) is not bool for k in ("automatic", "draft")):
        raise ValueError("publish.automatic and draft need true or false.")
    if options["on_accept"] not in ("record", "merge") or options["on_reject"] not in ("record", "close_draft"):
        raise ValueError("Invalid product review.")
    if not isinstance(options["preview_resource"], str):
        raise ValueError("preview_resource needs a resource ID.")
    if options["on_accept"] == "merge" and (options["draft"] or options["mode"] != "pull_request"):
        raise ValueError("Merge needs a pull request that is not a draft.")
    if options["on_reject"] == "close_draft" and (not options["draft"] or options["mode"] != "pull_request"):
        raise ValueError("close_draft needs a draft PR.")
    if options["planning_documents"] not in ("internal", "include"):
        raise ValueError("planning_documents needs internal or include.")
    for key in ("branch_prefix", "commit_prefix", "notes_resource", "body"):
        if not isinstance(options[key], str) or len(options[key]) > 8000:
            raise ValueError("Invalid publish." + key)
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_/-]{0,80}", options["branch_prefix"])
        or "//" in options["branch_prefix"]
    ):
        raise ValueError("Invalid branch prefix.")
    if not options["body"].strip():
        raise ValueError("Empty PR description.")
    if any(c in options["commit_prefix"] for c in "\r\n\0"):
        raise ValueError("Invalid commit prefix.")
    try:
        Template(options["body"]).substitute(
            dict.fromkeys(("title", "summary", "checks", "notes", "run_id", "files", "sha"), "")
        )
    except (ValueError, KeyError) as error:
        raise ValueError("Invalid variable in publish.body.") from error
    target = options["target"]
    if not isinstance(target, str) or not re.fullmatch(r"[\w][\w./-]{0,199}", target) or ".." in target:
        raise ValueError("Invalid target branch.")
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
                raise ValueError("The pull request was closed.")
        else:
            remote = client.get(f"https://api.github.com/repos/{repo}/git/ref/heads/{branch}")
            remote.raise_for_status()
            if remote.json()["object"]["sha"] != run["delivery"]["sha"]:
                raise ValueError("The published branch was changed.")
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
            raise ValueError("The PR contains a different revision.")
        from . import visual_review

        if run["delivery"].get("screenshots") or visual_review.configured(run.get("harness", {})):
            visual_review.attach(client, headers, repo, pr, run)
        return f"https://github.com/{repo}/pull/{int(pr['number'])}"


def publish(run_id, *, automatic=False):
    with core.LOCK:
        run = core.get("runs", run_id)
        if not run or run["state"] != "completed" or not run["branch"]:
            raise ValueError("Only completed result branches can be pushed.")
        if (run.get("product_review") or {}).get("choice") in ("reject", "revise"):
            raise ValueError("This result was set aside.")
        routed = result_routes.configured(run["flow"]) or "workflow_route" in run
        if routed and run.get("release_decision", {}).get("target") != "complete":
            raise ValueError("The handoff check did not approve individual publication.")
        project = core.get("projects", run["project_id"])
        settings = options(run, project)
        mode = settings["mode"]
        if mode in ("local", "none") or (automatic and not settings["automatic"]) or run.get("pr_url"):
            return core.public_run(run)
        if not run.get("delivery"):
            raise ValueError("Please start a new check attempt for this older run.")
        ref = "refs/heads/" + run["branch"]
        try:
            if run.get("run_inputs") or routed:
                target = "refs/heads/" + settings["target"]
                actual = core.command(
                    ["git", "ls-remote", "--refs", project["source"], target], env=core.git_auth_env(project)
                )
                if actual.split() != [run["base_sha"], target]:
                    run["publish_error"] = "The target branch has changed. Check the revision again."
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
                "The PR or image evidence is missing. Check the private image storage and write access, then publish again."
                if run["delivery"].get("screenshots") else
                "Publication failed. Check the target branch and the GitHub write access for "
                "Contents and Pull requests, then try again from the result."
            )
        core.put("runs", run_id, run)
        return core.public_run(run)


def links(run):
    url = run.get("pr_url")
    if not url or not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+", url):
        return []
    try:
        status = _request_action(run, "status")
    except (ValueError, KeyError, httpx.HTTPError):
        status = "Status unknown"
    return [{"type": "link", "url": url, "title": "GitHub PR #" + url.split("/")[-1], "status": status}]


def effect_label(effect):
    return {"merge": "Approve and merge", "close_draft": "Discard and close draft"}[effect]


def apply_review(run, effect, choice):
    if effect != "record" or (choice == "accept" and run.get("pr_url")):
        try:
            _request_action(run, effect)
        except httpx.HTTPError as error:
            raise ValueError("GitHub could not confirm the action. Check status and permissions.") from error


def _request_action(run, effect):
    project = core.get("projects", run["project_id"])
    repo = github_repo(project)
    match = re.fullmatch(r"https://github\.com/" + re.escape(repo or "") + r"/pull/(\d+)", run.get("pr_url") or "")
    if not match or not repo or not project.get("git_token"):
        raise ValueError("A connected pull request and GitHub access are required.")
    endpoint = f"https://api.github.com/repos/{repo}/pulls/{match[1]}"
    sha = run["delivery"]["sha"]
    target = options(run, project)["target"]
    with httpx.Client(headers={"Authorization": "Bearer " + project["git_token"]}, timeout=15, trust_env=False) as client:
        pr = client.get(endpoint).raise_for_status().json()
        if effect == "status":
            if pr["head"]["sha"] != sha:
                return "Revision changed"
            return "Integrated" if pr["merged"] else "Closed" if pr["state"] != "open" else "Draft" if pr["draft"] else "Open"
        if (pr["head"]["sha"] != sha or pr["head"]["ref"] != run["branch"]
                or (pr["head"]["repo"] or {}).get("full_name") != repo or pr["base"]["ref"] != target):
            raise ValueError("The PR has changed. Please check it again.")
        if pr["state"] != "open":
            if (effect == "merge" and pr["merged"]) or (effect == "close_draft" and not pr["merged"]):
                return
            raise ValueError("The PR is no longer open.")
        if effect == "close_draft":
            if not pr["draft"]:
                raise ValueError("Only your own draft PRs can be discarded.")
            client.patch(endpoint, json={"state": "closed"}).raise_for_status()
        elif effect == "merge":
            if (pr["draft"] or pr["base"]["sha"] != run["base_sha"] or pr.get("mergeable_state") != "clean"
                    or pr.get("mergeable") is not True):
                raise ValueError("Merge blocked. Check the target revision, draft status, reviews and CI.")
            result = client.put(endpoint + "/merge", json={"sha": sha, "merge_method": "merge"}).raise_for_status()
            if not result.json().get("merged"):
                raise ValueError("GitHub did not confirm the merge.")
