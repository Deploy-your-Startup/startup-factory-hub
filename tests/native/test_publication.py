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
    assert startup["publish"] == {"target": "staging", "automatic": False, "draft": False}
    for invalid in ("{mode: merge}", "{automatic: 1}", "{auto_merge: true}"):
        with pytest.raises(ValueError):
            overlay(invalid, portfolio)


@pytest.fixture
def result(monkeypatch):
    run = dict(
        id="abc",
        state="completed",
        branch="factory/abc",
        sha="def",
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
