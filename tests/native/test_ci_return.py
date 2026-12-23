"""Red GitHub CI travels through the real stages, a real Git remote and the same pull request."""

import json
import uuid
from types import SimpleNamespace

import httpx
import pytest

from test_verification_evidence import CHECK, Boundaries, connect_project, local_workspace
from windmill_factory import (
    contracts, core, delivery, engineer, execution, feature_layout, github_ci, line_review, linked_lines, pr_copy,
    publication,
)

TEMPLATE = "## Problem\n\nWhy it matters.\n\n## Solution\n\n## Checklist\n\n- [ ] **Docs** are updated\n"
LINE = """version: 1
workflows:
  feature:
    start: implement
    publish: {mode: pull_request, automatic: true, draft: true, target: main, ci: [QA], title_types: [feat, fix]}
    limits: {rework: 1}
    stations:
      implement:
        kind: agent
        inputs: [rework.findings]
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        checks: [checks.test]
        on: {pass: result, failed: rework}
      rework:
        kind: script
        outputs: {findings: array}
        on: {pass: implement, failed: stop}
      result:
        kind: agent
        on: {pass: complete, ci_failed: rework, failed: stop}
"""
SCRIPT_LINE = LINE.replace("result:\n        kind: agent", "result:\n        kind: script").replace(
    ", title_types: [feat, fix]", "")


class Author(Boundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        answer = {"status": "pass", "summary": "Done"}
        if context["station"] == "implement":
            self.server.received.append(context["inputs"].get("rework.findings"))
            if messages[-1]["role"] != "tool":
                text = "print('round %d')" % len(self.server.received)
                return {"role": "assistant", "content": None, "tool_calls": [{"id": "edit", "type": "function", "function": {
                    "name": "shell", "arguments": json.dumps({"command": f'echo "{text}" > app.py; printf pass > case.txt'})}}]}
            self.server.received.pop()
        if context["station"] == "result":
            self.server.drafts.append(messages[-1]["content"])
            answer.update(title="Update project", summary="## Problem\n\nWhy it matters.\n")
            if len(messages) > 2:
                answer.update(title="feat: add notice", summary="## Problem\n\nNo notice\n\n## Solution\n\nAdd it\n\n"
                              "## Checklist\n\n- [x] **Docs** are updated\n")
        return {"role": "assistant", "content": json.dumps(answer)}


@pytest.fixture
def published(tmp_path, monkeypatch, request):
    with local_workspace(tmp_path, Author) as (env, server, url):
        server.received, server.drafts = [], []
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Notice", {
            ".gitignore": "junit.xml\n", "check.py": CHECK, "PULL_REQUEST_TEMPLATE.md": TEMPLATE,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": getattr(request, "param", LINE),
        }, ["case.txt", "app.py"])
        remote = tmp_path / "project"
        github = SimpleNamespace(pr=None, conclusion=["failure"], writes=[])

        def respond(request):
            path = request.url.path
            if path.endswith("/jobs"):
                return httpx.Response(200, json={"jobs": [
                    {"name": "Browser", "conclusion": "failure", "steps": [
                        {"name": "Setup", "conclusion": "success"}, {"name": "Run tests", "conclusion": "failure"}]},
                    {"name": "Lint", "conclusion": "success"}]})
            branch = github.branch
            sha = core.git(remote, "rev-parse", "refs/heads/" + branch)
            if path.endswith("/actions/runs"):
                state = github.conclusion[min(len(github.writes), len(github.conclusion)) - 1]
                return httpx.Response(200, json={"workflow_runs": [dict(
                    id=1, name="QA", head_sha=sha, head_branch=branch, status="completed", conclusion=state)]})
            if "/git/ref/" in path:
                return httpx.Response(200, json={"object": {"sha": sha}})
            if request.method in ("POST", "PATCH"):
                github.writes.append((request.method, sha, json.loads(request.content)))
                github.pr = {"number": 7, "state": "open"}
            pr = github.pr and github.pr | {"head": {"sha": sha, "ref": branch, "repo": {"full_name": "org/repo"}}}
            if request.method == "GET" and path.endswith("/pulls"):
                return httpx.Response(200, json=[pr] if pr else [])
            return httpx.Response(200, json=pr)

        fake = SimpleNamespace(HTTPError=httpx.HTTPError, Client=lambda **kw: httpx.Client(
            transport=httpx.MockTransport(respond), headers=kw.get("headers")))
        monkeypatch.setattr(publication, "httpx", fake)
        monkeypatch.setattr(github_ci, "httpx", fake)
        monkeypatch.setattr(publication, "github_repo", lambda project: "org/repo")
        rid = core.start_run(project["id"], "Show the notice", project["factory_id"])["id"]
        env.setenv("WM_ROOT_FLOW_JOB_ID", core.get("runs", rid)["windmill_job_id"])
        read = core.get
        monkeypatch.setattr(core, "get", lambda table, key: (
            (read(table, key) or {}) | {"git_token": "fixture"} if table == "projects" else read(table, key)))
        github.branch = core.get("runs", rid)["flow"]["publish"]["branch_prefix"] + rid

        def job(operation, *args):
            env.setenv("WM_JOB_ID", str(uuid.uuid4()))
            return operation(rid, *args)

        def deliver(*stages):
            for stage in stages:
                assert core.get("runs", rid)["cursor"] == stage
                job(execution.execute_stage, stage)
                job(execution.checkpoint, "advance", stage)
            job(execution.checkpoint, "publish_pr")
            return job(execution.checkpoint, "github_ci")

        yield SimpleNamespace(rid=rid, github=github, server=server, remote=remote, deliver=deliver, job=job,
                              mirror=core.mirror(project))


def commit(repo, sha):
    """Everything Git stores in the commit: header lines and message."""
    header, _, message = core.git(repo, "cat-file", "commit", sha).partition("\n\n")
    return header, message


def verified(rid):
    return next(step["result"]["delivery"]["sha"] for step_id in reversed(core.get("runs", rid)["history"])
                if (step := core.get("steps", step_id))["stage"] == "verify")


def forge(repo, sha, part):
    """The same title on content nobody checked."""
    base = core.git(repo, "rev-parse", sha + "^")
    tree, parent = (base + "^{tree}", base) if part == "tree" else (sha + "^{tree}", sha)
    return core.git(repo, "-c", "user.name=Else", "-c", "user.email=else@example.invalid",
                    "commit-tree", tree, "-p", parent, "-m", "feat: add notice")


def test_red_ci_is_repaired_in_the_same_pull_request(published):
    # GIVEN a delivery that passed every check of the line, WHEN GitHub CI fails
    published.github.conclusion = ["failure", "success"]
    assert published.deliver("implement", "verify", "result")["returned"]
    run = core.get("runs", published.rid)
    assert (run["state"], run["cursor"]) == ("running", "rework")
    assert not published.job(execution.checkpoint, "cursor")["finished"]
    # A redelivered poll must not count twice.
    assert published.job(execution.checkpoint, "github_ci")["status"] == "withheld"
    # THEN the builder learns the failed job and the corrected commit updates the same pull request
    assert published.deliver("rework", "implement", "verify", "result")["status"] == "passed"
    first, second = published.server.received
    assert first is None and second[0]["problem"] == "QA / Browser / Run tests failed"
    run = core.get("runs", published.rid)
    assert run["state"] == "completed" and run["rework"] == 1 and not run.get("publish_error")
    (opened, old, body), (updated, new, _) = published.github.writes
    assert (opened, updated) == ("POST", "PATCH") and old != new == run["delivery"]["sha"]
    assert body["title"] == "feat: add notice" and "- [ ] **Docs**" in body["body"] and "[x]" not in body["body"]
    assert "type: description" in published.server.drafts[1] and "## Solution" in published.server.drafts[1]
    # AND the Factory Engineer sees the gap in the line's own checks
    assert any("Propose the missing check" in text for text in engineer.diagnose(published.rid)["findings"])
    rows = [{"run": run | {"order_id": key}, "steps": []} for key in "ab"]
    assert "2 red GitHub CI results" in " ".join(line_review.summarize(rows)["findings"])


def test_delivered_commit_carries_the_written_title(published):
    # GIVEN an agent that writes the title WHEN the first delivery and its CI repair are published
    published.github.conclusion = ["failure", "success"]
    branch = "refs/heads/" + published.github.branch
    delivered = []
    for stages in (("implement", "verify", "result"), ("rework", "implement", "verify", "result")):
        published.deliver(*stages)
        run = core.get("runs", published.rid)
        checked, sha = verified(published.rid), core.git(published.remote, "rev-parse", branch)
        # THEN each pushed commit has that title once and differs from the checked commit in its message only
        header, message = commit(published.remote, sha)
        assert message == "feat: add notice"
        assert commit(published.mirror, checked) == (header, "feat: Update project")
        assert f"parent {run['base_sha']}\n" in header and header.count("parent ") == 1
        # AND the record names both, while the checks keep proving the checked commit
        assert (run["delivery"]["sha"], run["delivery"]["verified_sha"]) == (sha, checked)
        assert core.get("steps", run["history"][-1])["result"]["candidate_sha"] == sha
        delivered.append(sha)
    assert delivered[0] != delivered[1] and [sha for _, sha, _ in published.github.writes] == delivered
    assert run["github_ci"]["sha"] == delivered[1] and run["ci_failures"][0]["sha"] == delivered[0]
    factory, project = linked_lines.target(run["factory_id"])
    assert linked_lines.source_input(run, factory, project)["sha"] == delivered[1]


@pytest.mark.parametrize("part", ["tree", "parent"])
def test_retitled_commit_with_other_content_is_never_recorded(published, monkeypatch, part):
    for stage in ("implement", "verify"):
        published.job(execution.execute_stage, stage)
        published.job(execution.checkpoint, "advance", stage)
    monkeypatch.setattr(delivery, "retitle", lambda repo, sha, subject: forge(repo, sha, part))
    with pytest.raises(ValueError, match="differs from the checked commit"):
        published.job(execution.execute_stage, "result")
    assert not core.get("runs", published.rid).get("delivery")
    assert not core.git(published.mirror, "for-each-ref", "refs/heads/" + published.github.branch)


@pytest.mark.parametrize("part", ["tree", "parent"])
def test_tampered_delivery_is_never_pushed(published, part):
    # GIVEN a completed delivery WHEN its record, station result and branch point at other content
    for stage in ("implement", "verify", "result"):
        published.job(execution.execute_stage, stage)
        published.job(execution.checkpoint, "advance", stage)
    run = core.get("runs", published.rid)
    forged = forge(published.mirror, run["delivery"]["sha"], part)
    step = core.get("steps", run["history"][-1])
    step["result"]["candidate_sha"] = run["delivery"]["sha"] = forged
    core.put("steps", step["id"], step)
    core.put("runs", run["id"], run)
    core.git(published.mirror, "update-ref", "refs/heads/" + run["branch"], forged)
    # THEN neither publication nor integration accepts it
    published.job(execution.checkpoint, "publish_pr")
    run = core.get("runs", published.rid)
    assert run["publish_error"] and not run["published"] and not published.github.writes
    assert not core.git(published.remote, "for-each-ref", "refs/heads/" + run["branch"])
    factory, project = linked_lines.target(run["factory_id"])
    assert linked_lines.source_input(run, factory, project) is None


def test_failed_push_is_retried_with_the_same_commit(published):
    hook = published.remote / ".git/hooks/pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    assert published.deliver("implement", "verify", "result")["status"] == "no_pull_request"
    run = core.get("runs", published.rid)
    sha = run["delivery"]["sha"]
    assert run["publish_error"] and not run["published"]
    hook.unlink()
    published.job(execution.checkpoint, "publish_pr")
    run = core.get("runs", published.rid)
    assert run["pr_url"] and not run.get("publish_error") and run["delivery"]["sha"] == sha
    assert core.git(published.remote, "rev-parse", "refs/heads/" + run["branch"]) == sha


@pytest.mark.parametrize("published", [SCRIPT_LINE], indirect=True)
def test_script_station_delivers_the_checked_commit_itself(published):
    published.github.conclusion = ["success"]
    assert published.deliver("implement", "verify", "result")["status"] == "passed"
    run = core.get("runs", published.rid)
    assert run["delivery"]["sha"] == verified(published.rid) and "verified_sha" not in run["delivery"]
    assert "verified_sha" not in core.get("steps", run["history"][-1])["result"]
    assert commit(published.remote, run["delivery"]["sha"])[1] == "feat: Update project"


def test_agent_delivery_from_an_earlier_hub_stays_valid(published):
    """Its result station recorded the checked commit as the delivered one."""
    published.deliver("implement", "verify", "result")
    run = core.get("runs", published.rid)
    step = core.get("steps", run["history"][-1])
    checked = run["delivery"].pop("verified_sha")
    del step["result"]["verified_sha"]
    step["result"]["candidate_sha"] = run["delivery"]["sha"] = checked
    run["state"] = "completed"
    core.put("steps", step["id"], step)
    core.git(published.mirror, "update-ref", "refs/heads/" + run["branch"], checked)
    factory, project = linked_lines.target(run["factory_id"])
    source = linked_lines.source_input(run, factory, project)
    assert source["sha"] == checked and "verified_sha" not in source


@pytest.mark.parametrize("title,prefix,subject", [
    ("Add tabs", "feat: ", "feat: Add tabs"), ("fix(ABC-1)!: keep focus", "feat: ", "fix(ABC-1)!: keep focus"),
    ("feat: add tabs", "feat: ", "feat: add tabs"), ("Feat: add tabs", "feat: ", "Feat: add tabs"),
    ("[Shop] Add tabs", "[Shop] ", "[Shop] Add tabs"), ("Add tabs", "", "Add tabs"),
    ("Search: show a notice", "feat: ", "feat: Search: show a notice"), (" Add  tabs\n", "feat: ", "feat: Add tabs"),
    ("fix: tidy tabs [Skip  CI]", "feat: ", "fix: tidy tabs Skip CI"),
])
def test_commit_subject(title, prefix, subject):
    assert delivery.subject(title, prefix) == subject


def test_exhausted_rounds_keep_the_pull_request(published):
    published.deliver("implement", "verify", "result")
    result = published.deliver("rework", "implement", "verify", "result")
    run = core.get("runs", published.rid)
    assert result["status"] == "failed" and run["state"] == "completed" and run["pr_url"]
    assert "Limit for rework reached" in run["publish_error"]


def test_a_foreign_commit_blocks_the_update(published):
    published.deliver("implement", "verify", "result")
    branch = "refs/heads/" + published.github.branch
    foreign = core.git(published.remote, "rev-parse", "HEAD")
    core.git(published.remote, "update-ref", branch, foreign)
    published.deliver("rework", "implement", "verify", "result")
    assert core.git(published.remote, "rev-parse", branch) == foreign
    assert core.get("runs", published.rid)["publish_error"]


def test_cancelled_ci_waits_for_a_person(published):
    published.github.conclusion = ["cancelled"]
    published.deliver("implement", "verify", "result")
    assert core.get("runs", published.rid)["state"] == "completed"


def test_ci_route_needs_ci_and_a_delivery():
    def load(text):
        return feature_layout.resolve_feature(contracts.overlay(text, {}), {})

    load(LINE)
    for broken in (LINE.replace(", ci: [QA]", ""), LINE.replace("on: {pass: verify,", "on: {pass: verify, ci_failed: stop,"),
                   LINE.replace("[feat, fix]", "['feat|x']")):
        with pytest.raises(ValueError):
            load(broken)


@pytest.mark.parametrize("title,valid", [
    ("feat: add tabs", True), ("fix(ABC-1)!: keep focus", True), ("Update project", False),
    ("feat: add tabs.", False), ("style: tidy", False), ("feat:add", False),
])
def test_title_form(title, valid):
    assert (pr_copy.problems({"title": title, "summary": "Text"}, "", ["feat", "fix"]) == []) == valid
