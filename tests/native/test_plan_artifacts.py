"""Private plan snapshots across real Git checkouts and station invocations."""
import json
import subprocess

import pytest
import yaml

from test_station_outputs import LINE
from test_verification_evidence import Boundaries, SplitBoundaries, CHECK, approve_order, connect_project, local_workspace
from windmill_factory import core, factory_config, plan_artifacts, artifact_store, actions


OUTPUTS = {"ticket": {"type": "file", "path": "owner.txt"},
           "cases": {"type": "directory", "path": "decisions"}}
DOCS = {"owner.txt": "Private text.\n", "decisions/ui/empty.md": "# Zero matches\n", "decisions/b.md": "B"}


def workflow(fields):
    doc = factory_config.parse(LINE)
    nodes = doc["workflows"]["feature"]["stations"]
    for node in nodes.values():
        for key in ("inputs", "outputs", "validate_outputs"):
            node.pop(key, None)
    nodes["specify"]["outputs"] = fields
    for stage in ("approval", "implement"):
        nodes[stage]["inputs"] = ["specify." + key for key in fields]
    return yaml.safe_dump(doc)


class Producer(Boundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        response = super().model(messages)
        if context["station"] == "implement":
            self.server.received = context
        if context["station"] == "specify" and "content" in response:
            result = json.loads(response["content"])
            result["documents"] = self.server.docs
            response["content"] = json.dumps(result)
        return response


@pytest.mark.parametrize("storage", ["local", "private", "brief", "omitted"])
def test_private_plan(tmp_path, storage):
    # GIVEN a separate operator-owned store or an inline brief
    with local_workspace(tmp_path, Producer) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.docs = {} if storage in ("brief", "omitted") else DOCS
        if storage == "private":
            repo = tmp_path / "private.git"
            subprocess.run(["git", "init", "--bare", repo], check=True)
            (core.DATA / "artifact-stores.json").write_text(json.dumps({
                "default": "mine", "stores": {"mine": {"type": "git", "repository": str(repo)}}}))
        raw = factory_config.parse(workflow(OUTPUTS if server.docs else {}))
        if storage == "omitted":
            del raw["workflows"]["feature"]["stations"]["specify"]["outputs"]
        project = connect_project(tmp_path / "project", "Artifacts", {
            ".gitignore": "junit.xml\n", "check.py": CHECK,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": yaml.safe_dump(raw),
        }, ["case.txt"])
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)
        saved = core.get("runs", run["id"])
        assert plan_artifacts.files(saved) == server.docs
        for name, body in server.docs.items():
            assert actions.artifact(run["id"], saved["spec_path"] + "/" + name) == body
        # WHEN the build runs in a fresh checkout after approval
        server.mode = "pass"
        station("implement")
        if server.docs:
            assert server.received["inputs"]["specify.cases"]["files"] == sorted(list(DOCS)[1:])
            assert server.received["inputs"]["specify.ticket"]["revision"] == saved["plan_snapshot"]["revision"]
        else:
            assert server.received["brief"] == saved["brief"]
        # THEN neither the private files nor their history are in the startup or the delivery description
        proof = station("verify")
        assert proof["status"] == "pass"
        assert "Private text" not in json.dumps(proof["delivery"])
        station("review")
        station("result")
        mirror = core.mirror(project)
        history = core.git(mirror, "log", "-p", "--all")
        assert "Private text" not in history and ".factory-inputs-" not in history
        assert core.git(mirror, "rev-parse", proof["delivery"]["sha"] + "^") == run["base_sha"]


class Author(Producer):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        if context["station"] != "result":
            return super().model(messages)
        self.server.author = context
        return {"role": "assistant", "content": json.dumps(
            {"status": "pass", "title": "Explain an empty search", "summary": "## Problem\nNo notice."})}


def test_pull_request_author_receives_the_plan_and_test_results(tmp_path):
    # GIVEN a delivery station that is an agent and binds a planning file, as the README recommends
    with local_workspace(tmp_path, Author) as (env, server, url):
        core.put("settings", "provider", {"base_url": url + "/v1", "name": "Demo model", "model": "fixture"})
        server.docs, server.mode = DOCS, "pass"
        raw = factory_config.parse(workflow(OUTPUTS))
        raw["workflows"]["feature"]["publish"]["mode"] = "pull_request"
        raw["workflows"]["feature"]["stations"]["result"].update(
            kind="agent", label="Write the pull request", inputs=["specify.ticket"])
        project = connect_project(tmp_path / "project", "Artifacts", {
            ".gitignore": "junit.xml\n", "check.py": CHECK,
            "factory-interface.yaml": "version: 1\nactions:\n  checks.test: {argv: [python3, check.py], report: junit.xml}\n",
            "factory.yaml": yaml.safe_dump(raw),
        }, ["case.txt"])
        run = core.start_run(project["id"], "Check the empty state", project["factory_id"])
        station = approve_order(run, env)
        for stage in ("implement", "verify", "review"):
            assert station(stage)["status"] == "pass"
        # WHEN the order reaches delivery THEN the author gets the declared file and the real test counts.
        result = station("result")
        assert result["status"] == "pass", result
        assert server.author["plan"] == {"owner.txt": DOCS["owner.txt"]}
        assert server.author["checks"] == [
            {"check": "checks.test", "result": "passed", "passed_tests": 1, "skipped_tests": 0}]
        assert core.get("runs", run["id"])["state"] == "completed"


@pytest.mark.parametrize("bad", ["", "../oops", "x/../y", ".git/config", "/root", "x//file", "folder\\file", "-x"])
def test_reject_unsafe_paths(bad):
    with pytest.raises(ValueError):
        plan_artifacts.path(bad)


def test_missing_changed_and_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "DATA", tmp_path)
    run = {"artifact_store": "local", "id": "test"}
    with pytest.raises(ValueError, match="Missing"):
        plan_artifacts.save(run, "1", OUTPUTS, {"owner.txt": "X"})
    with pytest.raises(ValueError, match="Unexpected"):
        plan_artifacts.save(run, "1", OUTPUTS, DOCS | {"other.md": "X"})
    first = plan_artifacts.save(run, "1", OUTPUTS, DOCS)
    second = plan_artifacts.save(run, "2", OUTPUTS, {"owner.txt": "Y", "decisions/new": "Z"})
    assert set(artifact_store.read(second)) == {"owner.txt", "decisions/new"}
    (tmp_path / "plan-snapshots" / first["revision"]).write_text("wrong")
    with pytest.raises(ValueError, match="changed"):
        artifact_store.read(first)


def test_repository_validation_and_approval_archive(tmp_path, monkeypatch):
    # GIVEN a GitHub stand-in and a reusable scoped token in the Hub
    import httpx
    from windmill_factory import github_artifacts
    spec = {"type": "github", "repository": "owner/factory-artifacts", "id": 41}
    info = {"full_name": spec["repository"], "id": 41, "permissions": {"push": True},
            "visibility": "private", "default_branch": "main"}
    received = []

    def boundary(request):
        assert request.url.host == "api.github.com"
        if request.method == "GET":
            if request.url.path.endswith("/main"):
                return httpx.Response(200, json={"object": {"sha": "a" * 40}})
            if "/git/commits/" in request.url.path:
                return httpx.Response(200, json={"tree": {"sha": "b" * 40}})
            return httpx.Response(200, json=info)
        received.append(json.loads(request.content))
        return httpx.Response(200, json={"sha": "c" * 40})

    real_client = httpx.Client
    monkeypatch.setattr(github_artifacts, "client", lambda token: real_client(transport=httpx.MockTransport(boundary)))
    with local_workspace(tmp_path, SplitBoundaries) as (_, server, url):
        core.put("projects", "demo", {"id": "demo", "source": "https://github.com/owner/example.git",
                                       "git_token": "fixture"})
        github_artifacts.configure(spec, {}, lambda *_: pytest.fail("Reuse the saved project token"))
        foreign = {"source": "https://github.com/company/example.git", "id": "work"}
        core.put("projects", "work", foreign)
        assert artifact_store.select("example", foreign) == "local"
        store = artifact_store.select("example", core.get("projects", "demo"))
        run = {"id": "order", "project_id": "demo", "artifact_store": store}
        run["plan_snapshot"] = plan_artifacts.save(run, "draft", OUTPUTS, DOCS)
        assert not received
        with pytest.raises(ValueError, match="GitHub owner"):
            artifact_store.publish(dict(run, project_id="work"))
        # WHEN the private repository becomes public or is replaced THEN no writes occur.
        for change in ({"visibility": "public"}, {"permissions": {"push": False}}, {"id": 42}):
            original = info.copy()
            info.update(change)
            with pytest.raises(ValueError):
                artifact_store.publish(run)
            info.update(original)
        assert not received
        # WHEN approved THEN archive the exact files with relative paths and a non-forced update.
        artifact_store.publish(run)
        prefix = "runs/order/" + run["plan_snapshot"]["revision"] + "/"
        assert {obj["path"]: obj["content"] for obj in received[0]["tree"]} == {prefix + k: v for k, v in DOCS.items()}
        assert received[-1]["force"] is False
        assert run["artifact_url"].endswith(prefix.rstrip("/"))
