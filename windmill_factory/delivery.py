"""Build a project-only commit before verification. Internal history never becomes its parent."""

import fnmatch
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from windmill_factory import core, verification, write_policy


def describe(work, run):
    if run["flow"].get("integration_approval"):
        return "Integrate checked results", " and ".join(item["title"] for item in run["run_inputs"])
    if "artifact_store" in run:
        return "Update project", "Verified project changes."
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
    if "artifact_store" not in run and policy["planning_documents"] == "internal":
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
        if "artifact_store" not in run and policy["planning_documents"] == "include" and name.startswith(run["spec_path"] + "/"):
            continue
        if write_policy.protected(name, run) or not any(fnmatch.fnmatchcase(name, pat) for pat in allowed):
            raise ValueError("Forbidden file in the result: " + name)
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


def subject(title, prefix):
    """The written title as commit subject. A title that already names its type keeps it."""
    title = " ".join(title.split())
    # GitHub skips every workflow when a commit message contains one of these markers.
    title = re.sub(r"\[(skip ci|ci skip|no ci|skip actions|actions skip)\]", r"\1", title, flags=re.I)
    typed = re.match(r"[a-z][a-z0-9-]*(?:\([^()]+\))?!?: \S", title) or title.lower().startswith(prefix.lower())
    return title if typed else prefix + title


def header(repo, sha):
    """Tree, parents, author, committer and dates exactly as Git stores them. Everything but the message."""
    return core.git(repo, "--no-replace-objects", "cat-file", "commit", sha).partition("\n\n")[0]


def retitle(repo, sha, message):
    """Copy the checked commit with another message. Repeating this yields the same commit."""
    return subprocess.run(
        ["git", "-c", "safe.directory=" + str(repo), "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"],
        input=f"{header(repo, sha)}\n\n{message}\n".encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=core.LOCAL_GIT_SECONDS, check=True,
    ).stdout.decode().strip()


def proof(delivered):
    """The commit the checks ran on. A retitled delivery records it separately."""
    return delivered.get("verified_sha") or delivered.get("sha")


def checked_revision(repo, delivered):
    """Return the checked commit after confirming that the delivered one differs from it in its message only."""
    checked = proof(delivered)
    if checked != delivered["sha"] and header(repo, checked) != header(repo, delivered["sha"]):
        raise ValueError("The delivered commit differs from the checked commit.")
    return checked


def verified_visit(run, visit, *, allow_historical_candidate=False):
    result = visit["result"]
    delivery = result.get("delivery")
    if run["flow"]["publish"]["mode"] != "none" and not (delivery and delivery.get("sha")):
        raise ValueError("A checked delivery commit is missing for the current revision.")
    tested_revision = delivery["sha"] if delivery else visit["input_sha"]
    verification.require_passing(result, run["harness"], tested_revision, legacy=not run["flow"].get("engine"))
    if delivery:
        mirror = core.mirror(core.get("projects", run["project_id"]))
        ref = f"refs/heads/candidates/{visit['id']}-{tested_revision}"
        ref_format = "--format=%(refname) %(objectname)"
        confirmed = core.git(mirror, "for-each-ref", ref_format, ref) == f"{ref} {tested_revision}"
        if (
            not confirmed and allow_historical_candidate and not run["flow"].get("engine")
            and all("outcome" not in check and "revision" not in check for check in result["checks"])
        ):
            # Early native workers pinned a passing visit by job ID alone.
            historical = f"refs/heads/candidates/{visit['id']}"
            confirmed = core.git(mirror, "for-each-ref", ref_format, historical) == f"{historical} {tested_revision}"
        if not confirmed:
            raise ValueError("The confirmed delivery commit is missing for this station visit.")
    return result


class ChangedCheckout(ValueError):
    pass


def record(work, checkout, candidate, job_id, result=None, harness=None):
    revision = candidate["sha"]
    if core.git(checkout, "rev-parse", "HEAD") != revision or core.git(
        checkout, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ChangedCheckout("The project check changed the delivery revision.")
    if result is None or harness is None:
        raise ValueError("Check evidence is missing for the handoff.")
    checks = verification.require_passing(result, harness, revision)
    from . import visual_review

    try:
        images = visual_review.retain(checkout, harness, checks)
    except (OSError, ValueError) as exc:
        raise ChangedCheckout("The checked screenshots are no longer available.") from exc
    core.git(work, "push", "origin", revision + ":refs/heads/candidates/" + job_id + "-" + revision)
    result["delivery"] = {**candidate, "checks": [check["action"] for check in checks]}
    for check in checks:
        if "scenes" in check:
            result["delivery"]["scenes"] = check["scenes"]
    if images:
        result["delivery"]["screenshots"] = images
