import json

import httpx
import pytest

from windmill_factory import contracts, core, plan_artifacts, publication, station_outputs


def test_overrides():
    def overlay(values, base):
        return contracts.overlay(
            "version: 1\nextends: hub\nworkflows:\n  feature:\n    publish: " + values, base
        )

    portfolio = overlay("{target: staging, automatic: false}", core.FLOW)
    startup = overlay("{draft: false}", portfolio)
    assert startup["publish"] == publication.DEFAULT | {
        "target": "staging",
        "automatic": False,
        "draft": False,
    }
    for invalid in ("{mode: merge}", "{automatic: 1}", "{auto_merge: true}"):
        with pytest.raises(ValueError):
            overlay(invalid, portfolio)


@pytest.fixture
def result(monkeypatch):
    run = dict(
        id="abc",
        state="completed",
        branch="factory/abc",
        sha="internal",
        delivery=dict(sha="def", title="Feature", summary="Summary", files=1, checks=["checks.test"]),
        harness={},
        task="Feature",
        project_id="p",
        published=False,
        messages=[],
        flow={},
    )
    project = dict(source="https://github.com/org/repo.git", git_token="fixture")
    monkeypatch.setattr(core, "get", lambda table, key: run if table == "runs" else project)
    monkeypatch.setattr(core, "put", lambda *args: None)
    monkeypatch.setattr(core, "public_run", lambda value: value)
    monkeypatch.setattr(core, "mirror", lambda project: "mirror")
    pushes = []
    monkeypatch.setattr(core, "command", lambda args, **kw: pushes.append(args))
    return run, pushes


def test_retry_partial_publication(result, monkeypatch):
    run, pushes = result
    calls = []

    def github(request):
        calls.append(request.method)
        if "/git/ref/" in request.url.path:
            return httpx.Response(200, json={"object": {"sha": "def"}})
        if request.method == "GET":
            return httpx.Response(200, json=[])
        assert request.url.path == "/repos/org/repo/pulls"
        data = json.loads(request.content)
        assert data["draft"] and data["base"] == "main" and data["head"] == "factory/abc"
        assert "checks.test" in data["body"] and "Summary" in data["body"]
        assert "def" in data["body"] and "internal" not in data["body"]
        if len(calls) == 3:
            return httpx.Response(403)
        head = {"sha": "def", "repo": {"full_name": "org/repo"}}
        return httpx.Response(201, json={"number": 7, "head": head})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(github), **kw))
    publication.publish("abc", automatic=True)
    assert run["published"] and run["publish_error"]
    assert core.publish("abc")["pr_url"] == "https://github.com/org/repo/pull/7"
    core.publish("abc")
    assert len(pushes) == 1 and calls == ["GET", "GET", "POST"] * 2
    assert "publish_error" not in run


def test_manual_branch_and_local(result):
    run, pushes = result
    run["flow"]["publish"] = {"mode": "local"}
    core.publish("abc")
    run["flow"]["publish"] = {"mode": "branch", "automatic": False}
    publication.publish("abc", automatic=True)
    assert not pushes
    core.publish("abc")
    assert pushes[0][-1] == "def:refs/heads/factory/abc"
    run["state"] = "stopped"
    with pytest.raises(ValueError):
        core.publish("abc")


def test_startup_template_and_no_delivery(result):
    # GIVEN a custom template and named notes WHEN formatting THEN no raw step log is copied.
    run, pushes = result
    run["messages"] = [{"station": "review", "text": "PRIVATE"}]
    run["harness"]["delivery_notes"] = "Read the upgrade guide."
    policy = publication.validate({"body": "$title ($files)\n\n$notes\n\n$checks"})
    assert publication.description(run, policy) == (
        "Feature (1)\n\nRead the upgrade guide.\n\n- `checks.test` passed"
    )
    run["flow"]["publish"] = {"mode": "none"}
    core.publish("abc")
    publication.publish("abc", automatic=True)
    assert pushes == []


def test_pre_delivery_history_cannot_be_pushed(result):
    run, pushes = result
    del run["delivery"]
    with pytest.raises(ValueError, match="check attempt"):
        core.publish("abc")
    assert pushes == []


def test_integration_stops_before_pushing_to_a_changed_base(result, monkeypatch):
    run, commands = result
    run.update(base_sha="before", run_inputs=[
        {"run_id": "first", "sha": "abc123"}, {"run_id": "second", "sha": "def456"},
    ])

    def remote(args, **kwargs):
        commands.append(args)
        return "after\trefs/heads/main"

    monkeypatch.setattr(core, "command", remote)
    publication.publish("abc")
    assert len(commands) == 1 and commands[0][1] == "ls-remote"
    assert not run["published"] and "target branch" in run["publish_error"]
    body = publication.description(run, publication.DEFAULT)
    assert all(value in body for value in ("first", "abc123", "second", "def456"))


def test_individual_delivery_requires_clean_receipt(result):
    run, commands = result
    run["flow"]["release_check"] = {"check": "git_merge"}
    for receipt in ({}, {"target": "integration"}, {"target": "stop"}):
        run["release_decision"] = receipt
        with pytest.raises(ValueError, match="individual publication"):
            publication.publish("abc")
    assert not commands


def test_product_review_is_bound_to_commit_and_never_implicitly_merges(result, monkeypatch):
    from windmill_factory import product_review
    run, _ = result
    sha = "a" * 40
    run["delivery"]["sha"] = sha
    with pytest.raises(ValueError):
        product_review.decide("abc", "b" * 40, "accept", "")
    assert product_review.decide("abc", sha, "accept", "")["effect"] == "record"
    with pytest.raises(ValueError):
        product_review.decide("abc", sha, "reject", "")


@pytest.mark.parametrize("effect", ["merge", "close_draft"])
def test_product_review_checks_target_and_refuses_changed_head(result, monkeypatch, effect):
    from windmill_factory import product_review
    run, _ = result
    sha = "a" * 40
    run.update(pr_url="https://github.com/org/repo/pull/42", base_sha="b" * 40)
    run["delivery"]["sha"] = sha
    merging = effect == "merge"
    run["flow"]["publish"] = {"draft": not merging, "on_accept" if merging else "on_reject": effect}
    pr = {"head": {"sha": "c" * 40, "ref": run["branch"], "repo": {"full_name": "org/repo"}},
          "base": {"ref": "main", "sha": run["base_sha"]}, "state": "open", "draft": not merging,
          "mergeable": True, "mergeable_state": "clean"}
    writes = []

    def github(request):
        if request.method == "GET":
            return httpx.Response(200, json=pr)
        writes.append((request.method, json.loads(request.content)))
        return httpx.Response(200, json={"merged": True, "state": "closed"})

    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(github), **kw))
    decision = "accept" if merging else "reject"
    with pytest.raises(ValueError):
        product_review.decide("abc", sha, decision, "")
    assert not writes
    pr["head"]["sha"] = sha
    product_review.decide("abc", sha, decision, "")
    assert writes == ([("PUT", {"sha": sha, "merge_method": "merge"})] if merging else [("PATCH", {"state": "closed"})])


def test_preview_is_optional_and_constrained(result, monkeypatch, tmp_path):
    from windmill_factory import product_review
    monkeypatch.setattr(core, "DATA", tmp_path)
    run, _ = result
    sha = "a" * 40
    run["delivery"]["sha"] = sha
    assert product_review.inspect_result("abc", sha)["items"] == []
    run["harness"]["preview"] = '{"url":"https://demo.example.org/{sha}"}'
    assert product_review.inspect_result("abc", sha)["items"][0]["url"].endswith(sha)
    for url in ("javascript:alert(1)", "http://example.org", "https://user:pass@example.org", "//bad"):
        with pytest.raises(ValueError):
            product_review.preview(json.dumps({"url": url}), sha)
    assert product_review.preview('{"url":"http://localhost:3000","expires":1}', sha) is None


def test_explicit_project_and_agent_delivery():
    from windmill_factory import blueprint, factory_config, feature_layout, flow, process_files

    document = factory_config.parse((core.ROOT / "examples/maintenance/factory.yaml").read_text())
    feature = document["workflows"]["feature"]
    feature["publish"]["ci"] = ["Unit", "Browser"]
    graph = contracts.overlay(process_files.dump(document), {})
    assert graph["explicit"] and graph["stations"]["publish"]["kind"] == "agent"
    assert graph == contracts.overlay(process_files.dump(blueprint.write(graph, {})), {})
    resolved = feature_layout.resolve_feature(graph, core.FLOW)
    compiled = json.dumps(flow.definition({"flow": resolved}))
    assert compiled.index("engine_push") < compiled.index("engine_ci_check")
    assert set(resolved["stations"]) == set(feature["stations"])
    del feature["stations"]["verify"]
    with pytest.raises(ValueError, match="Unknown station target: verify"):
        contracts.overlay(process_files.dump(document), core.FLOW)
    # A fully rewired remote route still cannot publish unchecked code.
    for node in feature["stations"].values():
        for outcome, target in node["on"].items():
            if target == "verify":
                node["on"][outcome] = "review" if outcome == "pass" else "stop"
    with pytest.raises(ValueError, match="verification station"):
        contracts.overlay(process_files.dump(document), core.FLOW)


def test_publish_copy_is_required():
    publication.validate_copy({"title": "Simple", "summary": "Description"})
    for bad in ("", "a\nb", None):
        with pytest.raises(ValueError):
            publication.validate_copy({"title": bad, "summary": "Description"})


def test_ci_requires_current_head_and_every_named_workflow(result):
    from windmill_factory import github_ci

    run, _ = result
    run["flow"]["publish"] = {"ci": ["Unit", "Browser"]}
    run["pr_url"] = "https://github.com/org/repo/pull/42"
    head = {"sha": "def", "ref": run["branch"], "repo": {"full_name": "org/repo"}}
    unit = dict(id=1, name="Unit", head_sha="def", head_branch=run["branch"], status="completed", conclusion="success")
    rows = [unit, dict(unit, name="Browser", head_sha="old")]

    def github(request):
        assert request.headers["Authorization"] == "Bearer fixture"
        if request.url.path.endswith("/42"):
            return httpx.Response(200, json={"head": head})
        assert request.url.params["head_sha"] == "def"
        return httpx.Response(200, json={"workflow_runs": rows})

    with httpx.Client(transport=httpx.MockTransport(github), headers={"Authorization": "Bearer fixture"}) as client:
        def status():
            return github_ci.observe(client, "org/repo", run)[0]

        assert status() == "pending"
        rows.append(dict(unit, name="Browser", conclusion="failure"))
        assert status() == "failed"
        rows.append(dict(unit, name="Browser", id=2))
        assert status() == "passed"
        head["sha"] = "replacement"
        assert status() == "changed"


def test_author_sees_the_change_and_only_declared_plan_files(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    core.git(repo, "init", "-q")
    identity = ("-c", "user.name=Test", "-c", "user.email=test@example.invalid")

    def commit(message):
        core.git(repo, "add", "-A")
        core.git(repo, *identity, "commit", "-qm", message)
        return core.git(repo, "rev-parse", "HEAD")

    (repo / ".github").mkdir()
    (repo / ".github/pull_request_template.md").write_text("## Problem\n## Solution\n")
    (repo / "app.txt").write_text("old\n")
    base = commit("base")
    (repo / "app.txt").write_text("partner tabs\n")
    sha = commit("change")
    stations = {
        "specify": {"role": "specify", "outputs": {
            "proposal": {"type": "file", "path": "proposal.md"}, "tasks": {"type": "file", "path": "tasks.md"}}},
        "result": {"role": "result", "kind": "agent", "operation": "handoff", "inputs": ["specify.proposal"]},
    }
    actions = {"checks.stack": {"tests": {"files": ["e2e/**/*.spec.ts"]}}}
    run = {"base_sha": base, "harness": {"actions": actions}, "flow": {"stations": stations}, "artifact_store": {}, "plan_snapshot": {"revision": "r"}}
    monkeypatch.setattr(
        plan_artifacts.artifact_store, "read", lambda snapshot: {"proposal.md": "Stores are hard to find", "tasks.md": "1. Do it"})
    candidate = {"sha": sha, "title": "Update project", "summary": "Verified project changes.", "checks": ["checks.lint", "checks.stack"]}
    evidence = {"delivery": candidate, "checks": [
        {"action": "setup.install", "outcome": "passed", "exit_code": 0},
        {"action": "checks.lint", "outcome": "passed", "exit_code": 0, "output": "private log"},
        {"action": "checks.stack", "outcome": "passed", "exit_code": 0, "report": {"tests": 400, "skipped": 3}},
    ]}

    def author(station):
        config = {"stage": "result", "workdir": str(repo), "context": {"inputs": {}}}
        publication.author(config, repo, run, evidence, station)
        with plan_artifacts.inputs(config, run, station):
            station_outputs.configure(config, station, {})
        return config["context"]

    context = author(stations["result"])
    assert "+partner tabs" in context["diff"] and "diff_truncated" not in context
    assert context["plan"] == {"proposal.md": "Stores are hard to find"}
    assert "## Problem" in context["guidance"][".github/pull_request_template.md"]
    # The author can report real test results, but never sees command output.
    assert context["checks"] == [
        {"check": "checks.lint", "result": "passed"},
        {"check": "checks.stack", "result": "passed", "passed_tests": 397, "skipped_tests": 3,
         "test_files": ["e2e/**/*.spec.ts"]},
    ]
    # Private planning stays out unless the line asks for it.
    assert "plan" not in author(dict(stations["result"], inputs=[]))
    monkeypatch.setattr(publication, "DIFF_LIMIT", 10)
    context = author(stations["result"])
    assert len(context["diff"]) == 10 and context["diff_truncated"]


@pytest.mark.parametrize("kind", ["agent", "script"])
def test_only_a_writing_handoff_reads_the_plan(kind):
    stations = {
        "specify": {"role": "specify", "outputs": {"proposal": {"type": "file", "path": "proposal.md"}}},
        "result": {"role": "result", "kind": kind, "inputs": ["specify.proposal"]},
    }
    if kind == "agent":
        plan_artifacts.validate(stations)
    else:
        with pytest.raises(ValueError, match="Invalid planning output consumer"):
            plan_artifacts.validate(stations)
