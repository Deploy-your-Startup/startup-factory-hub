"""One bounded observation per Windmill iteration, using the project's own Git connection."""

import time

import httpx

from . import core, execution, publication


def failed_jobs(client, repo, run, checks):
    """Names from the project's workflow files only. Logs can contain anything and stay on GitHub."""
    base = f"https://api.github.com/repos/{repo}/actions/runs"
    rows = client.get(base, params={"head_sha": run["delivery"]["sha"], "per_page": 100}).raise_for_status().json()
    latest = {row["name"]: row for row in sorted(rows["workflow_runs"], key=lambda r: (r["id"], r.get("run_attempt", 1)))
              if row["head_branch"] == run["branch"] and checks.get(row["name"]) == "failure"}
    found = []
    for name, row in latest.items():
        jobs = client.get(f"{base}/{int(row['id'])}/jobs", params={"per_page": 100}).raise_for_status().json()["jobs"]
        for job in jobs:
            if job["conclusion"] != "failure":
                continue
            steps = [step["name"] for step in job.get("steps", []) if step.get("conclusion") == "failure"]
            place = " / ".join([name, job["name"], *steps[:1]])[:300]
            found.append({
                "rule": "github_ci", "file": ".github/workflows", "problem": place + " failed",
                "fix": "Run the command of this workflow step yourself, correct the cause and repeat it. "
                       "The checks of this line passed, so they do not cover this failure.",
            })
    return found[:16]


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
    if not run.get("pr_url") or run.get("replaces"):
        return {"finished": True, "status": "no_pull_request"}
    project = core.get("projects", run["project_id"])
    repo = publication.github_repo(project)
    try:
        with httpx.Client(headers={"Authorization": "Bearer " + project["git_token"]},
                          timeout=10, trust_env=False) as client:
            state, checks = observe(client, repo, run)
            # Cancelled or blocked workflows need a person. Only failures can be repaired in the code.
            repairable = state == "failed" and all(value in ("success", "failure") for value in checks.values())
            if state == "failed" and {"pending", "missing"} & set(checks.values()):
                state = "pending"
            findings = failed_jobs(client, repo, run, checks) if repairable else []
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        state, checks, findings = "unavailable", {}, []
    if state == "pending" and time.time() - run.get("publication_started", run["finished"]) >= 1800:
        state = "timeout"
    result = {"status": state, "checks": checks, "sha": run["delivery"]["sha"], "finished": state != "pending"}
    with core.LOCK:
        latest = core.get("runs", run["id"])
        if latest["delivery"]["sha"] != result["sha"] or latest.get("pr_url") != run["pr_url"]:
            raise ValueError("The published result changed during CI.")
        latest["github_ci"] = result
        if state not in ("passed", "pending"):
            if state == "failed" and run["delivery"]["sha"] not in [item["sha"] for item in latest.get("ci_failures", [])]:
                latest.setdefault("ci_failures", []).append({"sha": run["delivery"]["sha"], "problems": [f["problem"] for f in findings]})
            latest["publish_error"] = f"GitHub CI: {state}. Check the PR and the project's Actions read access."
        core.put("runs", run["id"], latest)
    if findings and not run.get("publication_job_id") and execution.return_ci(run["id"], findings):
        return {**result, "returned": True}
    if result["finished"] and any("ci_failed" in s["next"] for s in run["flow"]["stations"].values() if "next" in s):
        from . import linked_lines

        linked_lines.on_completed(core.get("runs", run["id"]))
    return result
