"""Red GitHub CI travels through the real stages, a real Git remote and the same pull request."""

import json
import uuid
from types import SimpleNamespace

import httpx
import pytest

from test_verification_evidence import CHECK, Boundaries, connect_project, local_workspace
from windmill_factory import contracts, core, engineer, execution, feature_layout, github_ci, line_review, pr_copy, publication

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
def published(tmp_path, monkeypatch):
    with local_workspace(tmp_path, Author) as (env, server, url):
        server.received, server.drafts = [], []
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        project = connect_project(tmp_path / "project", "Notice", {
            ".gitignore": "junit.xml\n", "check.py": CHECK, "PULL_REQUEST_TEMPLATE.md": TEMPLATE,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": LINE,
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

        yield SimpleNamespace(rid=rid, github=github, server=server, remote=remote, deliver=deliver, job=job)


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
