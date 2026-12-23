"""Verify release routes with real Git delivery evidence and local Windmill jobs."""

import json
from types import SimpleNamespace

import httpx
import pytest
from test_linked_lines import LinkedBoundaries, completed, project_with_provider
from test_verification_evidence import local_workspace, run_checks
from windmill_factory import core, linked_lines, publication, release_routing


class RoutingBoundary(LinkedBoundaries):
    def model(self, messages):
        context = json.loads(messages[1]["content"])
        if context["station"] == "result":
            self.server.titles += 1
            return {"role": "assistant", "content": json.dumps(
                {"status": "pass", "title": f"Edit number {self.server.titles}", "summary": "An edit."})}
        if (
            self.server.mode == "independent"
            and context["station"] == "implement"
            and messages[-1]["role"] != "tool"
        ):
            return {
                "role": "assistant",
                "tool_calls": [
                    {
                        "id": "add-note",
                        "type": "function",
                        "function": {
                            "name": "shell",
                            "arguments": json.dumps({"command": "printf '%s' independent > note.txt"}),
                        },
                    }
                ],
            }
        return super().model(messages)


def project_for_routing(tmp_path, server, url):
    registered = project_with_provider(tmp_path, server, url)
    project = core.get("projects", registered["id"])
    project["allowed_paths"].append("note.txt")
    core.put("projects", project["id"], project)
    repo = tmp_path / "source"
    (repo / "case.txt").write_text("baseline")
    core.git(repo, "add", "case.txt")
    core.git(repo, "commit", "-qm", "Seed the common case")
    return project | {"factory_id": registered["factory_id"]}


def decide(source, *, clean="complete", conflict="integration"):
    with core.LOCK:
        run = core.get("runs", source["id"])
        run["flow"]["release_check"] = {
            "check": "git_merge",
            "next": {"clean": clean, "conflict": conflict, "failed": "stop"},
        }
        core.put("runs", run["id"], run)
        return release_routing.decide(run)


@pytest.mark.parametrize("author", ["script", "agent"])
def test_clean_comparison_and_exact_conflict_launch_with_replay(tmp_path, author):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        scope = {"project_id": project["id"], "factory_id": project["factory_id"]}
        first = core.start_run(task="First", **scope)
        duplicate = core.start_run(task="Duplicate", **scope)
        server.titles = 0
        with core.LOCK:
            for order in (first, duplicate):
                saved = core.get("runs", order["id"])
                saved["created"] = first["created"]
                saved["flow"]["stations"]["result"]["kind"] = author
                core.put("runs", saved["id"], saved)
        first = run_checks(first, "one", server, env)["run"]
        duplicate = run_checks(duplicate, "one", server, env)["run"]
        # Different titles must not hide that both deliver the same checked commit.
        assert (first["delivery"]["sha"] == duplicate["delivery"]["sha"]) == (author == "script")
        proofs = [run["delivery"].get("verified_sha", run["delivery"]["sha"]) for run in (first, duplicate)]
        assert proofs[0] == proofs[1]
        second = completed(project, env, server, "two")
        independent = completed(project, env, server, "independent")
        assert not linked_lines.read(project["factory_id"])["enabled"]

        # GIVEN two different checked edits and equivalent delivery commits WHEN an independent
        # result is checked THEN it compares each Git commit once and honors explicit withholding.
        clean = decide(independent, clean="stop")
        assert (clean["outcome"], clean["target"]) == ("clean", "stop")
        assert second["id"] in clean["partners"] and len(clean["partners"]) == 2
        chosen = next(source for source in (first, duplicate) if source["id"] in clean["partners"])
        assert server.integration_requests == []

        # WHEN the conflicting pair is checked THEN it starts one scoped integration from their
        # exact deliveries and reuses the saved run on callback replay.
        issue = decide(second)
        assert (issue["outcome"], issue["target"], issue["conflicts"]) == (
            "conflict",
            "integration",
            ["case.txt"],
        )
        assert issue["partners"] == [chosen["id"]]
        integrated = core.get("runs", issue["run_id"])
        assert [(item["run_id"], item["sha"]) for item in integrated["run_inputs"]] == [
            (source["id"], source["delivery"]["sha"]) for source in (second, chosen)
        ]
        assert decide(second)["run_id"] == issue["run_id"]
        # A distinct order with the same already-consumed delivery must not publish individually.
        alias = duplicate if chosen == first else first
        assert decide(alias)["target"] == "stop"
        after = decide(independent)
        assert (after["outcome"], after["partners"]) == ("clean", [])
        assert server.integration_requests == [issue["run_id"]]


def test_superseded_landed_and_unchecked_candidates(tmp_path):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        other = completed(project, env, server, "other")
        selected = completed(project, env, server, "selected")
        repo = core.mirror(project)
        branch = "refs/heads/" + other["branch"]
        core.git(repo, "update-ref", branch, other["sha"])

        # GIVEN an eligible order whose branch no longer matches proof WHEN the Git check
        # considers it THEN technical failure blocks release.
        failed = decide(selected)
        assert (failed["outcome"], failed["target"]) == ("failed", "stop")
        assert "check evidence" in failed["summary"]
        core.git(repo, "update-ref", branch, other["delivery"]["sha"])

        # GIVEN the older result is already part of the locally known target THEN it is skipped.
        target = "refs/heads/" + core.get("runs", selected["id"])["flow"]["publish"]["target"]
        core.git(repo, "update-ref", target, other["delivery"]["sha"])
        assert decide(selected)["partners"] == []
        core.git(repo, "update-ref", target, selected["base_sha"])

        # A newer attempt makes its earlier result ineligible even while the new attempt is queued.
        retry = core.retry_run(other["id"])
        assert retry["parent_run_id"] == other["id"]
        assert decide(selected)["partners"] == []
        assert decide(other)["target"] == "stop"
        assert server.integration_requests == []


def test_multiple_conflicts_or_explicit_stop_never_launch(tmp_path):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        first = completed(project, env, server, "first")
        second = completed(project, env, server, "second")
        third = completed(project, env, server, "third")
        earlier = core.get("runs", first["id"])
        target = earlier["flow"]["publish"]["target"]
        earlier["flow"]["publish"]["target"] = "other-branch"
        core.put("runs", earlier["id"], earlier)
        stopped = decide(third, conflict="stop")
        assert (stopped["outcome"], stopped["target"], stopped["partners"]) == (
            "conflict",
            "stop",
            [second["id"]],
        )
        earlier["flow"]["publish"]["target"] = target
        core.put("runs", earlier["id"], earlier)
        ambiguous = decide(third)
        assert (ambiguous["outcome"], ambiguous["target"]) == ("conflict", "stop")
        assert set(ambiguous["partners"]) == {first["id"], second["id"]}
        assert ambiguous["conflicts"] == ["case.txt"]
        assert server.integration_requests == []


def test_release_action_real_checkout_and_review(tmp_path):
    import socket
    import threading
    import time
    from windmill_factory import preview_service, product_review, release_actions

    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        repo = tmp_path / "source"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        (repo / "demo.py").write_text("""import http.server, os, pathlib
assert pathlib.Path("case.txt").read_text().strip() != "baseline"
pathlib.Path(os.environ["FACTORY_PREVIEW_FILE"]).write_text('{"path": "/case.txt"}')
http.server.HTTPServer(("127.0.0.1", int(os.environ["FACTORY_PORT"])),
                       http.server.SimpleHTTPRequestHandler).serve_forever()
""")
        core.git(repo, "add", "demo.py")
        with (repo / "factory-interface.yaml").open("a") as out:
            out.write("  scripts.demo: {argv: [python3, demo.py]}\n")
        with (repo / "factory.yaml").open("a") as out:
            out.write("""    routing:
      start: test
      stations:
        test:
          uses: action
          preview: true
          action: scripts.demo
          on: {pass: publish, failed: stop}
""")
        core.git(repo, "commit", "-qam", "Add delivery action")

        def slot():
            for _ in range(600):
                for root in (core.DATA / "release-actions").glob("*-*"):
                    if (root / "request").exists() and len(root.name) == 53:
                        preview_service.dispatch(root, port)
                        return
                time.sleep(0.1)

        thread = threading.Thread(target=slot, daemon=True)
        thread.start()
        run = completed(project, env, server, "one")
        sha = run["delivery"]["sha"]
        assert run["release_decision"]["target"] == "complete"
        assert any(item["type"] == "preview" for item in product_review.inspect_result(run["id"], sha)["items"])
        product_review.decide(run["id"], sha, "accept", "")
        thread.join(timeout=10)
        assert (release_actions.directory(run) / "ended").exists()
        assert not any(item["type"] == "preview" for item in product_review.inspect_result(run["id"], sha)["items"])


def test_release_action_fails_closed(tmp_path):
    import pytest
    from windmill_factory import result_routes, preview_service

    node = {"uses": "action", "action": "scripts.demo", "next": {"pass": "complete", "failed": "stop"}}
    for change in ({"action": "bash"}, {"preview": 1}, {"next": {"pass": "complete", "failed": "complete"}}):
        with pytest.raises(ValueError):
            result_routes.validate_graph({"start": "test", "stations": {"test": node | change}})
    root = tmp_path / ("a" * 12 + "-" + "b" * 40)
    root.mkdir()
    (root / "request").write_text('{"deadline":0}')
    preview_service.dispatch(root, 0)
    assert json.loads((root / "result").read_text()) == {"pass": False}


def test_closed_pull_request_no_longer_blocks_a_replacement(tmp_path):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        old = completed(project, env, server, "one")
        replacement = completed(project, env, server, "two")
        with core.LOCK:
            run = core.get("runs", old["id"])
            run["pr_url"] = "https://github.com/org/repo/pull/7"
            core.put("runs", run["id"], run)
        read, github_project = core.get, {"source": "https://github.com/org/repo.git", "git_token": "fixture"}
        env.setattr(core, "get", lambda table, key: (
            read(table, key) | github_project if table == "projects" else read(table, key)
        ))
        answer = {}

        def github(request):
            assert (request.method, request.url.path) == ("GET", "/repos/org/repo/pulls/7")
            pull = {"state": "closed", "merged": False, "draft": True, "head": {"sha": old["delivery"]["sha"]}}
            return httpx.Response(answer.get("status", 200), json=pull | answer.get("pull", {}))

        client = httpx.Client
        # Only the GitHub lookup is stubbed. Windmill records keep using the local boundary.
        env.setattr(publication, "httpx", SimpleNamespace(
            HTTPError=httpx.HTTPError,
            Client=lambda **kw: client(**kw | {"transport": httpx.MockTransport(github)}),
        ))

        # GIVEN an open, merged, changed or unreadable PR THEN its result still counts as a conflict.
        for answer in (
            {"pull": {"state": "open"}}, {"pull": {"merged": True}},
            {"pull": {"head": {"sha": "0" * 40}}}, {"status": 403},
        ):
            held = decide(replacement, conflict="stop")
            assert (held["outcome"], held["target"], held["partners"]) == ("conflict", "stop", [old["id"]])

        # WHEN the owner closed the PR without merging THEN the replacement is delivered on its own.
        answer = {}
        clean = decide(replacement)
        assert (clean["outcome"], clean["target"], clean["partners"]) == ("clean", "complete", [])
        assert server.integration_requests == []
