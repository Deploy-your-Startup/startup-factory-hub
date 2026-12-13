"""Build a project-only commit before verification. Internal history never becomes its parent."""

import fnmatch
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from windmill_factory import core, write_policy


def describe(work, run):
    proposal = core.git(work, "show", run["sha"] + ":" + run["spec_path"] + "/proposal.md")
    heading, _, body = proposal.partition("\n")
    title = heading.lstrip("# ").strip() or " ".join(run["task"].split())
    paragraphs = [part.strip() for part in body.split("\n\n") if part.strip()]
    summary = next((p for p in paragraphs if not p.startswith("#")), "")
    return title[:100], summary[:2000]


def prepare(work, run, project):
    """Use a separate checkout so project checks see exactly the tree we will push."""
    base = run["base_sha"]
    policy = run["flow"]["publish"]
    title, summary = describe(work, run)
    core.git(work, "merge-base", "--is-ancestor", base, run["sha"])
    internal = [".factory"]
    if policy["planning_documents"] == "internal":
        internal.append(run["spec_path"])
    for path in internal:
        if core.git(work, "ls-tree", "HEAD", "--", path) or core.git(work, "ls-tree", base, "--", path):
            core.git(work, "restore", "--staged", "--source", base, "--", path)
    names = (
        subprocess.check_output(
            ["git", "-C", str(work), "diff", "--cached", "--no-renames", "--name-only", "-z", base]
        )
        .decode()
        .split("\0")[:-1]
    )
    allowed = write_policy.allowed_paths(run, project)
    for name in names:
        if policy["planning_documents"] == "include" and name.startswith(run["spec_path"] + "/"):
            continue
        if write_policy.protected(name, run) or not any(fnmatch.fnmatchcase(name, pat) for pat in allowed):
            raise ValueError("Unzulässige Datei im Ergebnis: " + name)
    tree = core.git(work, "write-tree")
    core.git(work, "restore", "--staged", "--source", "HEAD", "--", ".")
    command = ["commit-tree", tree, "-p", base, "-m", policy["commit_prefix"] + title]
    if run["flow"].get("engine"):
        # Every check of an unchanged tree must observe the same delivery commit.
        date = datetime.fromtimestamp(run["created"], timezone.utc).isoformat()
        sha = core.command(
            ["git", "-C", str(work), *command],
            env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
        )
    else:
        sha = core.git(work, *command)
    checkout = Path(work).parent / "candidate"
    core.git(work, "worktree", "add", "--detach", str(checkout), sha)
    return checkout, {"sha": sha, "title": title, "summary": summary, "files": len(names)}


def record(work, checkout, candidate, job_id):
    if core.git(checkout, "rev-parse", "HEAD") != candidate["sha"] or core.git(
        checkout, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ValueError("Die Projektprüfung hat den Lieferstand verändert.")
    core.git(
        work, "push", "origin", candidate["sha"] + ":refs/heads/candidates/" + job_id + "-" + candidate["sha"]
    )
