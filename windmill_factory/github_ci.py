"""One bounded observation per Windmill iteration, using the project's own Git connection."""

import time

import httpx

from . import core, publication


def observe(client, repo, run):
    sha = run["delivery"]["sha"]
    base = f"https://api.github.com/repos/{repo}"
    head = client.get(base + "/pulls/" + run["pr_url"].split("/")[-1]).raise_for_status().json()["head"]
    if head["sha"] != sha or head["ref"] != run["branch"] or head["repo"]["full_name"].lower() != repo.lower():
        return "changed", {}
    response = client.get(base + "/actions/runs", params={"head_sha": sha, "per_page": 100})
    rows = response.raise_for_status().json()["workflow_runs"]
    checks = dict.fromkeys(run["flow"]["publish"]["ci"], "missing")
    for item in sorted(rows, key=lambda row: (row["id"], row.get("run_attempt", 1))):
        name = item["name"]
        if name in checks and item["head_sha"] == sha and item["head_branch"] == run["branch"]:
            checks[name] = item["conclusion"] if item["status"] == "completed" else "pending"
    if all(value == "success" for value in checks.values()):
        return "passed", checks
    if any(value not in ("missing", "pending", "success") for value in checks.values()):
        return "failed", checks
    return "pending", checks


def check(run):
    if not run.get("pr_url"):
        return {"finished": True, "status": "no_pull_request"}
    project = core.get("projects", run["project_id"])
    repo = publication.github_repo(project)
    try:
        with httpx.Client(headers={"Authorization": "Bearer " + project["git_token"]},
                          timeout=10, trust_env=False) as client:
            state, checks = observe(client, repo, run)
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        state, checks = "unavailable", {}
    if state == "pending" and time.time() - run.get("publication_started", run["finished"]) >= 1800:
        state = "timeout"
    result = {"status": state, "checks": checks, "sha": run["delivery"]["sha"], "finished": state != "pending"}
    with core.LOCK:
        latest = core.get("runs", run["id"])
        if latest["delivery"]["sha"] != result["sha"] or latest.get("pr_url") != run["pr_url"]:
            raise ValueError("The published result changed during CI.")
        latest["github_ci"] = result
        if state not in ("passed", "pending"):
            latest["publish_error"] = f"GitHub CI: {state}. Check the PR and the project's Actions read access."
        core.put("runs", run["id"], latest)
    return result
