"""Git and editor coverage for the station policy and its binding Hub limits."""

from copy import deepcopy

import pytest

from test_contracts import WORKFLOW, commit, repo  # noqa: F401
from test_process_files import apply_preview, connected  # noqa: F401
from windmill_factory import actions, contracts, core, factory_config, tool_policy


def test_git_alias_cannot_relax_hub_policy(repo):  # noqa: F811
    # GIVEN a Hub guard for implementation and a renamed project station.
    base = deepcopy(core.FLOW)
    base["stations"]["implement"]["tool_policy"] = {"*": "ask", "unknown": "deny"}
    path = repo / "factory.yaml"
    path.write_text(WORKFLOW + """
      builder:
        role: implement
        tool_policy: {'*': allow, shell: allow, unknown: pause}
""")
    # WHEN resolving the real commit THEN all constraints still apply to the renamed agent.
    flow, _ = contracts.resolve(repo, commit(repo), base)
    station = flow["stations"]["builder"]
    assert tool_policy.resolve(station, "shell") == "ask"
    assert tool_policy.resolve(station, "unknown") == "deny"
    assert tool_policy.resolve(flow["stations"]["specify"], "shell") == "allow"


def test_action_policy_narrows_existing_access(repo):  # noqa: F811
    # GIVEN one fixed project action and a denied shell.
    (repo / "factory.yaml").write_text(WORKFLOW + """
      implement:
        tools: [checks.unit]
        tool_policy: {'*': deny, checks.unit: ask, unknown: pause}
""")
    # WHEN resolving the project THEN an exception to the wildcard only applies to that action.
    flow, _ = contracts.resolve(repo, commit(repo), core.FLOW)
    station = flow["stations"]["implement"]
    assert tool_policy.resolve(station, "checks.unit") == "ask"
    assert tool_policy.resolve(station, "shell") == "deny"
    assert tool_policy.resolve(station, "undeclared") == "pause"


@pytest.mark.parametrize("extra", [
    "implement: {tool_policy: {unknown: allow}}",
    "implement: {tool_policy: {shell: sometimes}}",
    "implement: {tool_policy: {checks.unit: allow}}",
    "implement: {tool_policy: {invalid: allow}}",
    "implement: {tool_policy: [shell]}",
    "implement: {tool_policy: {shell: deny, shell: allow}}",
    "result: {tool_policy: {shell: deny}}",
])
def test_bad_policy_rejected_before_execution(repo, extra):  # noqa: F811
    # GIVEN an invalid policy WHEN validating a snapshot THEN the run cannot start.
    (repo / "factory.yaml").write_text(WORKFLOW + f"      {extra}\n")
    with pytest.raises(ValueError, match="tool_policy|unique"):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_editor_round_trip_preserves_snapshot_and_clears_only_this_project(connected):  # noqa: F811
    # GIVEN an approved rule in one disposable repository.
    _, root = connected
    initial = factory_config.read("alpha")
    rules = {"shell": "ask", "unknown": "pause"}
    updated = apply_preview(initial, stage="implement", selection={"tool_policy": rules})
    # WHEN reading the pinned order and removing the rule through another approved edit.
    project = core.get("projects", "alpha")
    flow, _ = contracts.snapshot(project, project["sha"], factory_config.parse(updated["content"]))
    assert actions.read_factory_config("alpha", "implement")["effective"]["stations"]["implement"]["tool_policy"] == rules
    apply_preview(updated, stage="implement", selection={"tool_policy": {}})
    # THEN the pinned policy remains available and neither project retains unwanted fields.
    assert flow["stations"]["implement"]["tool_policy"] == rules
    for name in ("alpha", "beta"):
        assert "tool_policy" not in (root / name / "factory.yaml").read_text()
