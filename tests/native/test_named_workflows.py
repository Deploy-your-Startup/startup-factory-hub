"""Named delivery lines use one immutable Git result, including across nested calls."""

import pytest

from test_contracts import commit, repo as repo_fixture
from test_linked_lines import completed, replay_completion
from test_release_routing import RoutingBoundary, project_for_routing
from test_station_routing import finish_integration
from test_verification_evidence import local_workspace
from windmill_factory import contracts, core, factory_config, linked_lines, release_routing, result_routes

repo = repo_fixture

CALL = """      deliver:
        uses: workflow
        workflow: release
        on: {completed: publish, failed: stop}
"""

LINES = """  release:
    label: Delivery check
    start: scope
    stations:
      scope:
        uses: workflow
        workflow: changes
        on: {completed: compare, failed: stop}
      compare:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
  changes:
    start: scope
    stations:
      scope:
        uses: changed_files
        paths: [case.txt]
        on: {matched: complete, unmatched: stop, failed: stop}
"""

PROJECT = """version: 1
extends: hub
workflows:
  feature:
    stations:
      verify: {setup: [setup.local], checks: [checks.unit]}
      result: {on: {pass: deliver}}
""" + CALL + LINES

HUB = """routing:
  start: deliver
  stations:
""" + CALL + "workflows:\n" + LINES


def test_project_portfolio_and_designer_resolve_identical_named_lines(repo):
    # GIVEN the same graph as a complete Hub document, a portfolio rule and a project rule
    base = factory_config.validate(core.CONFIG_PATH.read_text() + "\n" + HUB)
    expected = base["routing"]
    (repo / "factory.yaml").write_text(PROJECT)
    sha = commit(repo)
    # WHEN another commit opts out THEN the previous snapshot and its labels stay pinned.
    (repo / "factory.yaml").write_text(
        PROJECT.split("      result:")[0] + "    routing: false\n"
    )
    disabled, _ = contracts.resolve(repo, commit(repo), base, portfolio=PROJECT)
    assert "routing" not in disabled
    project, _ = contracts.resolve(repo, sha, core.FLOW)
    portfolio = contracts.overlay(PROJECT, core.FLOW)
    assert project["routing"] == expected == portfolio["routing"]
    assert expected["workflows"]["release"]["label"] == "Delivery check"
    assert result_routes.graph(project) == expected
    assert linked_lines.workflow_route(expected) == {
        "line": "release", "station": "combine", "next": {"completed": "complete", "failed": "stop"}
    }


@pytest.mark.parametrize("old,new", [
    ("workflow: changes", "workflow: absent"),
    ("workflow: changes", "workflow: release"),
    ("workflow: release", "workflow: integration"),
    ("workflow: changes", "workflow: integration"),
    ("conflict: combine", "conflict: scope"),
    ("matched: complete", "matched: scope"),
    ("unmatched: stop", "unmatched: absent"),
    ("failed: stop", "failed: publish"),
    ("changes:", "feature:"),
    ("uses: changed_files", "uses: script"),
    ("label: Delivery check", "label: {}"),
    ("label: Delivery check", "run: true"),
    ("    start: scope", "    start: compare"),
    ("workflow: changes", "workflow: experiment"),
    ("workflow: integration", "workflow: changes"),
    ("completed: publish, failed: stop}\n  release:",
     "completed: later, failed: stop}\n      later: {uses: git_merge, on: {clean: complete, conflict: stop, failed: stop}}\n  release:"),
])
def test_bad_calls_never_reach_windmill(old, new):
    # GIVEN an invalid reference, cycle, unreachable line, unsafe edge or bypass of a caller's gate
    # WHEN previewing the YAML THEN the Hub rejects it before starting a job.
    assert old in PROJECT
    with pytest.raises(ValueError):
        contracts.overlay(PROJECT.replace(old, new), core.FLOW)


def test_reuse_is_bounded_even_for_acyclic_fanout():
    # GIVEN two consecutive sites for the same reusable line within each caller
    def chain(count):
        content = PROJECT.split("  release:")[0].replace("workflow: release", "workflow: check0")
        for index in range(count):
            child = f"check{index+1}" if index+1 < count else "changes"
            content += f"""  check{index}:
    start: one
    stations:
      one: {{uses: workflow, workflow: {child}, on: {{completed: two, failed: stop}}}}
      two: {{uses: workflow, workflow: {child}, on: {{completed: complete, failed: stop}}}}
"""
        return content + "  changes:" + LINES.split("  changes:")[1]

    # WHEN expanding the graph THEN actual visits are bounded, not just the number of declarations.
    assert len(contracts.overlay(chain(4), core.FLOW)["routing"]["workflows"]) == 5
    with pytest.raises(ValueError, match="64"):
        contracts.overlay(chain(5), core.FLOW)


def test_nested_git_workflow_returns_dispatches_and_respects_parent_stop(tmp_path):
    with local_workspace(tmp_path, RoutingBoundary) as (env, server, url):
        project = project_for_routing(tmp_path, server, url)
        source = tmp_path / "source"
        path = source / "factory.yaml"
        # GIVEN a full file check, a second named line for merging and one workflow call
        from textwrap import indent

        routing = "    routing:\n      start: deliver\n      stations:\n" + indent(CALL, "  ")
        path.write_text(path.read_text() + routing + LINES)
        core.git(source, "commit", "-qam", "Configure nested delivery workflows")

        # WHEN the file filter holds a delivery THEN the caller's Git gate is never reached.
        held = completed(project, env, server, "independent")["release_decision"]
        assert held["target"] == "stop"
        assert [step["outcome"] for step in held["steps"]] == ["called", "called", "unmatched"]
        # WHEN a matching commit arrives THEN nested completion returns to the caller's next gate.
        first = completed(project, env, server, "one")
        clean = first["release_decision"]
        assert (clean["outcome"], clean["target"]) == ("clean", "complete")
        assert [(step.get("line"), step["station"], step["outcome"]) for step in clean["steps"]] == [
            (None, "deliver", "called"), ("release", "scope", "called"),
            ("changes", "scope", "matched"), ("release", "scope", "completed"),
            ("release", "compare", "clean"), (None, "deliver", "completed"),
        ]
        assert clean["steps"][3]["target"] == "compare"
        assert not server.integration_requests

        # WHEN a genuine conflict occurs THEN the external child gets exactly one dispatch.
        second = completed(project, env, server, "two")
        decision = second["release_decision"]
        assert (decision["outcome"], decision["target"]) == ("conflict", "integration")
        assert decision["steps"][-1]["line"] == "release"
        assert decision["steps"][-1]["outcome"] == "started"
        replay_completion(second, env)
        with core.LOCK:
            assert release_routing.decide(core.get("runs", second["id"]))["run_id"] == decision["run_id"]
        assert server.integration_requests == [decision["run_id"]]
        child = finish_integration(core.get("runs", decision["run_id"]), env, server)
        assert not child["flow"].get("routing")
        assert child["release_decision"]["target"] == "complete"
        assert child["release_decision"]["steps"][0]["line"] == "release"

        # WHEN the parent withholds publication THEN even a successful child must remain local.
        restricted = contracts.overlay(PROJECT.replace("completed: publish", "completed: stop", 1), core.FLOW)
        route = linked_lines.workflow_route(restricted["routing"])
        assert route["next"]["completed"] == "stop"


def test_experiment_route_inherits_independently_of_named_delivery(repo):
    # GIVEN a Hub with a connected experiment and its own delivery rules
    rule = "  experiment: {on: {approved: {workflow: feature}}}\n"
    configured = factory_config.validate(core.CONFIG_PATH.read_text() + "\n" + HUB + rule)
    # WHEN a project opts out of one, the other still applies.
    (repo / "factory.yaml").write_text(PROJECT + "  experiment: false\n")
    release_only, _ = contracts.resolve(repo, commit(repo), configured)
    assert release_only["routing"] == configured["routing"]
    assert "experiment_handoff" not in release_only
    (repo / "factory.yaml").write_text(PROJECT.split("      result:")[0] + "    routing: false\n")
    experiment_only, _ = contracts.resolve(repo, commit(repo), configured)
    assert "routing" not in experiment_only
    assert experiment_only["experiment_handoff"] == {"workflow": "feature"}
    # A designer opt-out overrides the portfolio unless explicitly re-enabled in the project.
    off = factory_config.validate(core.CONFIG_PATH.read_text() + "\nworkflows: {experiment: false}")
    disabled, _ = contracts.resolve(repo, core.git(repo, "rev-parse", "HEAD"), off, portfolio=PROJECT + rule)
    assert "experiment_handoff" not in disabled
    (repo / "factory.yaml").write_text(PROJECT + rule)
    enabled, _ = contracts.resolve(repo, commit(repo), off)
    assert enabled["experiment_handoff"] == {"workflow": "feature"}
    for invalid in ("true", "{on: {approved: {workflow: integration}}}", "{on: {failed: {workflow: feature}}}"):
        with pytest.raises(ValueError, match="experiment"):
            contracts.overlay(PROJECT + "  experiment: " + invalid + "\n", core.FLOW)
