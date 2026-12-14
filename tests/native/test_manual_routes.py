"""Start the integration workflow manually without skipping a delivery decision."""

from test_linked_lines import LinkedBoundaries, action, completed, enable, project_with_provider
from test_verification_evidence import local_workspace
from windmill_factory import core

GRAPH = """    routing:
      start: files
      stations:
        files:
          uses: changed_files
          paths: [case.txt]
          on: {matched: compare, unmatched: stop, failed: stop}
        compare:
          uses: git_merge
          on: {clean: complete, conflict: combine, failed: stop}
        combine:
          uses: workflow
          workflow: integration
          on: {completed: stop, failed: stop}
"""


def configure(tmp_path, project, graph):
    source = tmp_path / "source"
    path = source / "factory.yaml"
    path.write_text(path.read_text() + graph)
    core.git(source, "commit", "-qam", "Configure delivery graph")
    core.git(core.mirror(project), "fetch", "origin", "HEAD")
    stored = core.get("projects", project["id"])
    stored["sha"] = core.git(source, "rev-parse", "HEAD")
    core.put("projects", project["id"], stored)


def test_manual_pairing_preserves_the_workflow_continuation(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN two previously verified results and a new graph withholding the joint delivery
        project = project_with_provider(tmp_path, server, url)
        factory = project["factory_id"]
        ids = [completed(project, env, server, name)["id"] for name in ("first", "second")]
        configure(tmp_path, project, GRAPH)

        # WHEN the owner selects both and retries the resulting child
        view = action("read_linked_line", factory)["data"]
        assert view["enabled"] and view["routing"]["start"] == "files"
        child = action("start_linked_line", factory, value={"run_ids": ids})["data"]
        saved = core.get("runs", child["id"])
        saved.update(state="stopped", stopped=True)
        core.put("runs", child["id"], saved)
        retry = core.retry_run(child["id"])

        # THEN neither attempt can fall back to automatic publication.
        expected = {"station": "combine", "next": {"completed": "stop", "failed": "stop"}}
        assert child["workflow_route"] == retry["workflow_route"] == expected
        assert "routing" not in retry["configuration"]["flow"]


def test_manual_start_cannot_bypass_a_stopped_or_absent_workflow(tmp_path):
    with local_workspace(tmp_path, LinkedBoundaries) as (env, server, url):
        # GIVEN an old manual link and a graph that stops every result
        project = project_with_provider(tmp_path, server, url)
        factory = project["factory_id"]
        enable(factory)
        first = completed(project, env, server, "first")
        configure(tmp_path, project, GRAPH.replace("matched: compare", "matched: stop").split("        compare:")[0])
        second = completed(project, env, server, "second")
        assert core.get("runs", second["id"])["release_decision"]["target"] == "stop"

        # WHEN a manual start is requested THEN the old link cannot override the graph.
        view = action("read_linked_line", factory)["data"]
        assert not view["enabled"] and view["trigger"] == "routing"
        assert [item["run_id"] for item in view["eligible"]] == [first["id"]]
        ids = [first["id"], second["id"]]
        assert action("start_linked_line", factory, value={"run_ids": ids})["error"]["status"] == 409
        assert not server.integration_requests
