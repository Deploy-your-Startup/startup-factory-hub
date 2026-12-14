import json

import httpx
import pytest

from windmill_factory import contracts, core, publication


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
    with pytest.raises(ValueError, match="Prüfversuch"):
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
    assert not run["published"] and "Zielbranch" in run["publish_error"]
    body = publication.description(run, publication.DEFAULT)
    assert all(value in body for value in ("first", "abc123", "second", "def456"))


def test_individual_delivery_requires_clean_receipt(result):
    run, commands = result
    run["flow"]["release_check"] = {"check": "git_merge"}
    for receipt in ({}, {"target": "integration"}, {"target": "stop"}):
        run["release_decision"] = receipt
        with pytest.raises(ValueError, match="Einzelveröffentlichung"):
            publication.publish("abc")
    assert not commands
