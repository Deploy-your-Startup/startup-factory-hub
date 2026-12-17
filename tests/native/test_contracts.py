"""Exercise the same Git → workflow → worker boundary as an order, without a model."""

import subprocess

import pytest

from windmill_factory import contracts, core, model_registry, worker

INTERFACE = """version: 1
resources:
  testing.policy: {path: policy.md}
actions:
  setup.local: {argv: [python3, -c, "open('ready', 'w').close()"]}
  checks.unit: {argv: [python3, test.py, "a b; touch surprise"], report: results.xml}
"""
WORKFLOW = """version: 1
extends: hub
workflows:
  feature:
    acceptance: local
    stations:
      approval: {wait_seconds: 900}
      verify:
        on: {failed: {to: stop}}
        setup: [setup.local]
        checks: [checks.unit]
        step_seconds: 45
      review:
        inputs: [testing.policy]
        agent_turns: 71
"""


def commit(repo):
    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            text=True,
        ).strip()

    git("add", ".")
    git("commit", "-m", "Project configuration")
    return git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "policy.md").write_text("Require a passing test")
    (tmp_path / "factory-interface.yaml").write_text(INTERFACE)
    (tmp_path / "factory.yaml").write_text(WORKFLOW)
    (tmp_path / "test.py").write_text(
        "from pathlib import Path\nimport sys\n"
        "assert Path('ready').exists() and sys.argv[1:] == ['a b; touch surprise']\n"
        "Path('results.xml').write_text('<testsuite><testcase name=\"example\"/></testsuite>')\n"
    )
    return tmp_path


def verify(repo, harness):
    return worker.main(
        {"stage": "verify", "workdir": str(repo), "command_timeout": 10, "harness": harness}, None
    )


def test_pinned_actions(repo):
    # GIVEN a project without mise WHEN its checkout changes THEN only pinned argument vectors run.
    sha = commit(repo)
    (repo / "factory-interface.yaml").write_text("version: 9")
    portfolio = WORKFLOW.replace("agent_turns: 71", "agent_turns: 55\n        label: Audit")
    flow, harness = contracts.resolve(repo, sha, core.FLOW, portfolio=portfolio)
    assert flow["acceptance"] == "local"
    assert flow["stations"]["verify"]["next"]["failed"] == "stop"
    assert flow["stations"]["approval"]["wait_seconds"] == 900
    assert flow["stations"]["review"]["agent_turns"] == 71
    assert flow["stations"]["review"]["label"] == "Audit"
    assert flow["stations"]["verify"]["step_seconds"] == 45
    result = verify(repo, harness)
    assert result["status"] == "pass"
    assert result["checks"][-1]["report"] == {"tests": 1, "skipped": 0}
    assert not (repo / "surprise").exists()
    assert verify(repo, harness)["status"] == "failed"  # stale report


@pytest.mark.parametrize(
    "name,content",
    [
        ("factory.yaml", WORKFLOW.replace("to: stop", "to: result")),
        ("factory-interface.yaml", None),
        ("factory-interface.yaml", INTERFACE.replace("policy.md", "../outside")),
        ("factory-interface.yaml", INTERFACE.replace("policy.md", "unknown.md")),
        ("factory-interface.yaml", INTERFACE.replace("checks.unit", "checks.other")),
        ("factory-interface.yaml", INTERFACE + "  checks.unit: {argv: [true]}\n"),
        ("factory-interface.yaml", INTERFACE + "  checks.extra: {argv: [echo]}\n"),
        ("factory.yaml", WORKFLOW.replace("checks.unit", "checks.unknown")),
        ("factory.yaml", WORKFLOW.replace("testing.policy", "missing.policy")),
        ("factory.yaml", WORKFLOW.replace("agent_turns: 71", "agent_turns: 0")),
        ("factory.yaml", WORKFLOW.replace("agent_turns: 71", "next: {pass: result}")),
        ("factory.yaml", WORKFLOW.replace("acceptance: local", "acceptance: bypass")),
        ("factory.yaml", WORKFLOW.replace("verify:", "typo:")),
    ],
)
def test_bad_contract_stops_before_work(repo, name, content):
    # GIVEN misleading tool files WHEN a required contract is broken THEN no heuristic fills the gap.
    (repo / "mise.toml").write_text('[tasks.test]\nrun = "true"\n')
    (repo / "package.json").write_text('{"scripts":{"test":"true"}}')
    if content is None:
        (repo / name).unlink()
    else:
        (repo / name).write_text(content)
    with pytest.raises(ValueError):
        contracts.resolve(repo, commit(repo), core.FLOW)
    assert not (repo / "ready").exists()


def test_symlink_resource_denied(repo):
    # GIVEN a linked resource WHEN reading the pinned tree THEN the worker never follows the link.
    (repo / "policy.md").unlink()
    (repo / "policy.md").symlink_to("test.py")
    with pytest.raises(ValueError, match="regular file"):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_failed_report_blocks_exit_zero(repo):
    # GIVEN an unsuccessful JUnit test WHEN the runner exits zero THEN verification still fails.
    path = repo / "test.py"
    path.write_text(path.read_text().replace('name="example"/>', 'name="example"><failure/></testcase>'))
    _, harness = contracts.resolve(repo, commit(repo), core.FLOW)
    assert verify(repo, harness)["status"] == "failed"


def test_feature_line_uses_pinned_project_and_hub_choices(repo):
    # GIVEN a split line in Git WHEN a hall selects one reviewer THEN the exact path is executable.
    from windmill_factory import factory_config, feature_layout as line

    (repo / "factory.yaml").write_text(
        WORKFLOW.replace(
            "    stations:",
            "    line: {plan_review: false, split_build: true, second_review: true}\n"
            "    stations:\n      frontend: {label: Interface, agent_turns: 9}",
        )
    )
    sha = commit(repo)
    flow, _ = contracts.resolve(repo, sha, core.FLOW)
    assert list(flow["stations"]) == [
        "specify",
        "approval",
        "implement",
        "frontend",
        "verify",
        "review",
        "second_review",
        "result",
        "rework",
    ]
    assert flow["stations"]["specify"]["next"]["pass"] == "approval"
    assert flow["stations"]["frontend"]["label"] == "Interface"
    assert flow["stations"]["review"]["next"]["pass"] == "second_review"
    assert flow["stations"]["second_review"]["next"]["pass"] == "result"
    assert flow["stations"]["verify"]["next"]["failed"] == "stop"
    base = line.configure(core.FLOW, {**flow["line"], "review": False}, core.FLOW)
    resolved, _ = contracts.resolve(repo, sha, base)
    assert "review" not in resolved["stations"]
    assert resolved["stations"]["verify"]["next"]["pass"] == "second_review"
    assert resolved["stations"]["frontend"]["agent_turns"] == 9
    assert "frontend" not in core.FLOW["stations"]
    # WHEN attempting to wire a shortcut THEN even an otherwise valid split line is rejected.
    resolved["stations"]["implement"]["next"]["pass"] = "result"
    with pytest.raises(ValueError):
        factory_config.validate_flow(resolved)


@pytest.mark.parametrize(
    "options",
    [
        "review: false, second_review: false",
        "approval: false",
        "split_build: 1",
        "unknown: true",
    ],
)
def test_bad_line_is_rejected_before_jobs(repo, options):
    # GIVEN an invalid line in the pinned project WHEN resolving it THEN no command is started.
    (repo / "factory.yaml").write_text(
        WORKFLOW.replace("    stations:", "    line: {" + options + "}\n    stations:")
    )
    with pytest.raises(ValueError):
        contracts.resolve(repo, commit(repo), core.FLOW)
    assert not (repo / "ready").exists()


def test_reactivating_stations_keeps_edits_but_rebuilds_the_edges():
    # GIVEN edited optional jobs WHEN disabled and restored THEN labels and stop routes survive.
    from windmill_factory import factory_config, feature_layout as line

    full = dict.fromkeys(line.DEFAULTS, True)
    modified = line.configure(core.FLOW, full, core.FLOW)
    for name in line.OPTIONAL:
        modified["stations"][name]["instructions"] = "Keep " + name
    modified["stations"]["second_review"]["next"]["revise"] = "stop"
    minimal = line.configure(modified, {"plan_review": False}, core.FLOW)
    factory_config.validate_flow(minimal)
    assert set(minimal["inactive_stations"]) == {"plan_review", "frontend", "second_review"}
    assert minimal["stations"]["review"]["next"]["pass"] == "result"
    single = line.configure(minimal, full | {"review": False}, core.FLOW)
    factory_config.validate_flow(single)
    assert single["stations"]["verify"]["next"]["pass"] == "second_review"
    restored = line.configure(single, full, core.FLOW)
    assert factory_config.validate_flow(restored) == modified
    minimal["inactive_stations"]["frontend"]["agent_turns"] = 0
    with pytest.raises(ValueError, match="agent_turns"):
        factory_config.validate_flow(minimal)


@pytest.mark.parametrize("mode", ["none", "local", "branch", "pull_request"])
def test_delivery_follows_project(repo, mode):
    import json
    from windmill_factory import flow, publication

    # GIVEN a portfolio that publishes automatically and a different startup policy
    policy = "{mode: " + mode + ", automatic: false, notes_resource: testing.policy}"
    (repo / "factory.yaml").write_text(
        WORKFLOW.replace("    stations:", "    publish: " + policy + "\n    stations:")
    )
    base = {**core.FLOW, "publish": {"mode": "pull_request", "automatic": True}}
    # WHEN resolving the pinned interface and building native Windmill jobs
    effective, harness = contracts.resolve(repo, commit(repo), base, portfolio=WORKFLOW)
    run = {"flow": effective}
    settings = publication.options(run, {"source": "https://github.com/example/project"})
    jobs = json.dumps(flow.definition(run))
    # THEN only the selected destination is available, even after a designer edit
    assert settings["mode"] == mode and not settings["automatic"]
    assert harness["delivery_notes"] == "Require a passing test"
    assert ("result" in effective["stations"]) == (mode != "none")
    assert ('"id": "result"' in jobs) == (mode != "none")
    assert effective["stations"]["review"]["next"].get("pass") == ("complete" if mode == "none" else "result")


@pytest.mark.parametrize("planning", ["internal", "include"])
def test_clean_delivery_history(repo, planning, tmp_path_factory):
    from windmill_factory import delivery

    # GIVEN a project with its own docs, internal evidence and a generated plan
    (repo / "openspec").mkdir()
    (repo / "openspec/original.md").write_text("project file")
    base = commit(repo)
    plan = "openspec/changes/factory-abc"
    (repo / plan).mkdir(parents=True)
    (repo / plan / "proposal.md").write_text("# Add welcome message\n\nExplain the first step.")
    (repo / ".factory").mkdir()
    (repo / ".factory/result.patch").write_text("internal")
    (repo / "app.py").write_text("print('hello')")
    internal = commit(repo)
    run = {
        "sha": internal,
        "project_id": "test",
        "base_sha": base,
        "spec_path": plan,
        "flow": {"publish": core.FLOW["publish"] | {"planning_documents": planning}},
    }
    # WHEN creating the exact checkout for verification
    work = tmp_path_factory.mktemp("job") / "repo"
    core.command(["git", "clone", str(repo), str(work)])
    core.git(work, "config", "user.name", "Test")
    core.git(work, "config", "user.email", "test@example.invalid")
    candidate, result = delivery.prepare(work, run, {"allowed_paths": ["app.py"]})
    # THEN only the base is a parent, and no internal history can be reached
    assert core.git(candidate, "rev-parse", "HEAD^") == base
    assert core.git(candidate, "rev-parse", "HEAD") == result["sha"]
    assert not (candidate / ".factory").exists()
    assert (candidate / plan / "proposal.md").exists() == (planning == "include")
    assert (candidate / "openspec/original.md").read_text() == "project file"
    assert (candidate / "app.py").exists() and (work / ".factory/result.patch").exists()
    (candidate / "app.py").write_text("changed by checks")
    with pytest.raises(ValueError, match="changed"):
        delivery.record(work, candidate, result, "check")


def test_brief_and_repair_contract(repo):
    # GIVEN a project-defined conversation WHEN resolving its Git snapshot THEN only the brief pairs.
    path = repo / "factory.yaml"
    path.write_text(
        WORKFLOW.replace(
            "      approval:",
            """      specify:
        crew: pair
        draft_action: Draft ticket
        refinement: Ask about scope first.
      approval:""",
        )
    )
    flow, _ = contracts.resolve(repo, commit(repo), core.FLOW)
    stations = flow["stations"]
    assert len(stations) == 8 and "feedback" not in stations
    assert stations["specify"]["draft_action"] == "Draft ticket"
    assert stations["specify"]["refinement"] == "Ask about scope first."
    assert stations["rework"]["kind"] == "script"
    assert "stop" not in stations
    path.write_text(WORKFLOW.replace("      approval:", "      implement: {crew: pair}\n      approval:"))
    with pytest.raises(ValueError, match="crew"):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_upgrade_saved_line_keeps_owner_choices():
    # GIVEN an existing ten-station editor document WHEN opening it THEN retain choices without mutating history.
    import yaml
    from windmill_factory import factory_config

    prior = yaml.safe_load(core.CONFIG_PATH.read_text())
    stations = prior["stations"]
    for field in ("crew", "refinement", "draft_action"):
        del stations["specify"][field]
    stations["specify"]["instructions"] = "Read the team rules."
    stations["specify"]["next"]["questions"] = "feedback"
    stations["plan_review"]["next"]["questions"] = "feedback"
    stations["plan_review"]["next"]["revise"] = "stop"
    stations["result"]["next"]["pass"] = "feedback"
    stations["stop"] = {"number": 9, "kind": "script", "label": "Stop", "next": {"pass": "feedback"}}
    stations["rework"].update(kind="agent", agent_turns=21)
    stations["feedback"] = {"number": 10, "kind": "script", "label": "Feedback", "next": {}}
    prior["limits"]["rework"] = 2
    content = factory_config.upgrade_document(yaml.safe_dump(prior))
    current = factory_config.validate(content)
    assert current["stations"]["specify"]["crew"] == "pair"
    assert current["stations"]["specify"]["instructions"] == "Read the team rules."
    assert current["stations"]["plan_review"]["next"]["revise"] == "stop"
    assert current["limits"]["rework"] == 2
    assert current["stations"]["rework"]["kind"] == "script"
    assert len(current["stations"]) == 8 and len(stations) == 10
    assert factory_config.upgrade_document(content) == content


def test_budget_overlays(repo):
    from windmill_factory import budgets

    # GIVEN a portfolio limit and an additional station cap pinned by the project
    portfolio = WORKFLOW.replace(
        "    stations:", "    limits: {budget: {max_cost: 5}}\n    stations:"
    ).replace("agent_turns: 71", "budget: {max_cost: 1}")
    project = WORKFLOW.replace(
        "    stations:", "    limits: {budget: {max_tokens: 30000}}\n    stations:"
    ).replace("agent_turns: 71", "budget: {max_tokens: 2000}")
    (repo / "factory.yaml").write_text(project)
    flow, _ = contracts.resolve(repo, commit(repo), core.FLOW, portfolio=portfolio)
    # WHEN overriding only one field at launch THEN the other three ceilings remain.
    assert budgets.configured(flow, {"review": {"max_tokens": 4000}}) == {
        "run": {"max_cost": 5, "max_tokens": 30000},
        "review": {"max_cost": 1, "max_tokens": 4000},
    }
    assert budgets.configured(flow)["review"]["max_tokens"] == 2000


@pytest.mark.parametrize(
    "bad", ["{max_tokens: true}", "{max_cost: .nan}", "{max_cost: -1}", "{max_token: 10}"]
)
def test_invalid_station_budget(repo, bad):
    # GIVEN a malformed Git contract WHEN resolving a run THEN refuse it before doing any work.
    (repo / "factory.yaml").write_text(WORKFLOW.replace("agent_turns: 71", "budget: " + bad))
    with pytest.raises(ValueError):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_local_skill_private_selection(repo, monkeypatch, tmp_path_factory):
    """Only explicit Hub selections reach the station. Re-import keeps a pinned snapshot."""
    from copy import deepcopy
    from windmill_factory import local_skills

    data = tmp_path_factory.mktemp("catalog")
    monkeypatch.setattr(core, "DATA", data)
    root = data / ".codex/skills"
    skill = root / "guide/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("FIRST_PRIVATE_TEXT")
    external = data / "installed"
    external.mkdir()
    (external / "SKILL.md").write_text("EXTERNAL_GUIDE")
    (external / "private.txt").write_text("DO_NOT_COPY")
    (root / "linked").symlink_to(external)
    (root / "broken").symlink_to(data / "missing")
    (root / "link").mkdir()
    (root / "link/SKILL.md").symlink_to(skill)
    assert local_skills.sync(data, [root]) == 2
    items = local_skills.catalog(data)
    assert [item["name"] for item in items] == ["guide", "linked"]
    assert local_skills.read(data, items[1]["id"]) == "EXTERNAL_GUIDE"
    assert not any("DO_NOT_COPY" in p.read_text() for p in (data / "local-skills").iterdir())
    assert "FIRST_PRIVATE_TEXT" not in str(items)
    key = items[0]["id"]
    (repo / "factory.yaml").write_text(WORKFLOW + f"        skills: [{key}]\n")
    sha = commit(repo)
    with pytest.raises(ValueError, match="in the Hub"):
        contracts.resolve(repo, sha, core.FLOW)
    base = deepcopy(core.FLOW)
    base["stations"]["review"]["skills"] = [key]
    flow, harness = contracts.resolve(repo, sha, base)
    assert flow["stations"]["review"]["skills"] == [key]
    assert "FIRST_PRIVATE_TEXT" not in str(harness)
    skill.write_text("SECOND_PRIVATE_TEXT")
    local_skills.sync(data, [root])
    assert local_skills.catalog(data)[0]["id"] != key
    assert local_skills.read(data, key) == "FIRST_PRIVATE_TEXT"
    (data / "local-skills" / key).write_text("CHANGED")
    with pytest.raises(ValueError, match="changed"):
        contracts.resolve(repo, sha, base)
    with pytest.raises(ValueError, match="Invalid"):
        local_skills.read(data, "skills.codex.../secret")


def test_release_routes_are_pinned_and_can_be_disabled(repo):
    from windmill_factory import integration_line

    rule = """    release_check:
      check: git_merge
      on:
        clean: {to: complete}
        conflict: {to: integration}
        failed: {to: stop}
"""
    playbook = WORKFLOW.replace("    stations:", rule + "    stations:")
    (repo / "factory.yaml").write_text(playbook)
    sha = commit(repo)
    (repo / "factory.yaml").write_text(WORKFLOW + "    release_check: false\n")
    resolved, _ = contracts.resolve(repo, sha, core.FLOW)
    assert resolved["release_check"]["next"] == {"clean": "complete", "conflict": "integration", "failed": "stop"}
    assert "release_check" not in integration_line.resolve(resolved)
    from windmill_factory import factory_config
    from textwrap import dedent

    base = factory_config.validate(core.CONFIG_PATH.read_text() + "\n" + dedent(rule))
    assert base["release_check"] == resolved["release_check"]
    inherited, _ = contracts.resolve(repo, sha, base)
    assert inherited["release_check"] == resolved["release_check"]
    disabled, _ = contracts.resolve(repo, commit(repo), core.FLOW, portfolio=playbook)
    assert "release_check" not in disabled
    for invalid in (
        rule.replace("git_merge", "unknown"), rule.replace("failed: {to: stop}", "failed: {to: complete}"),
        rule.replace("integration", "complete"), rule.replace("clean: {to: complete}", ""),
        rule.replace("clean: {to: complete}", "clean: {to: integration}"),
    ):
        with pytest.raises(ValueError, match="release_check"):
            contracts.overlay(playbook.replace(rule, invalid), core.FLOW)


ROUTING = """routing:
  start: touched
  stations:
    touched:
      uses: changed_files
      paths: ["backend/**", "tools/?.py"]
      on: {matched: merge_probe, unmatched: publish, failed: stop}
    merge_probe:
      uses: git_merge
      on: {clean: {to: publish}, conflict: combine, failed: stop}
    combine:
      uses: workflow
      workflow: integration
      on: {completed: complete, failed: stop}
"""

INLINE = """      deliver:
        role: result
        on: {pass: {to: touched}}
      touched:
        uses: changed_files
        paths: ["backend/**", "tools/?.py"]
        on: {matched: merge_probe, unmatched: publish, failed: stop}
      merge_probe:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: complete, failed: stop}
"""

LEGACY = """release_check:
  check: git_merge
  on: {clean: complete, conflict: integration, failed: stop}
"""


def test_inline_routes_and_designer_share_one_pinned_graph(repo):
    from textwrap import indent
    from windmill_factory import factory_config, result_routes

    # GIVEN renamed handoff, short and long edges, and a legacy override in the designer
    playbook = WORKFLOW.replace("failed: {to: stop}", "failed: stop") + INLINE
    (repo / "factory.yaml").write_text(playbook)
    sha = commit(repo)
    base = factory_config.validate(core.CONFIG_PATH.read_text() + "\n" + LEGACY)
    # WHEN resolving the pinned document after the checkout opts out
    (repo / "factory.yaml").write_text(WORKFLOW + "    routing: false\n")
    pinned, _ = contracts.resolve(repo, sha, base)
    # THEN the same graph as a designer or portfolio rule follows verified delivery
    hub = factory_config.validate(core.CONFIG_PATH.read_text() + "\n" + ROUTING)
    portfolio = contracts.overlay(WORKFLOW + indent(ROUTING, "    "), core.FLOW)
    assert pinned["routing"] == hub["routing"] == portfolio["routing"] == result_routes.graph(pinned)
    assert "release_check" not in pinned
    assert pinned["stations"]["deliver"]["role"] == "result"
    assert pinned["stations"]["verify"]["next"]["failed"] == "stop"
    assert pinned["routing"]["stations"]["merge_probe"]["next"]["clean"] == "complete"
    assert pinned["routing"]["stations"]["touched"]["paths"] == ["backend/**", "tools/?.py"]
    assert result_routes.graph(base)["stations"]["release_check"]["next"]["conflict"] == "integration"
    disabled, _ = contracts.resolve(repo, commit(repo), base, portfolio=playbook)
    assert result_routes.graph(disabled) is None


def test_routing_inheritance_can_replace_or_disable_old_or_new_rules(repo):
    from textwrap import indent
    from windmill_factory import factory_config, result_routes

    # GIVEN a portfolio routing graph and an unchanged project
    sha = commit(repo)
    portfolio = WORKFLOW + indent(ROUTING, "    ")
    content = core.CONFIG_PATH.read_text() + "\n"
    # WHEN the Hub disables the rule, the saved opt-out still takes precedence.
    disabled = factory_config.validate(content + "    \nrelease_check: false\n")
    flow, _ = contracts.resolve(repo, sha, disabled, portfolio=portfolio)
    assert not result_routes.configured(flow)
    # WHEN a Hub graph overrides a legacy portfolio rule, THEN a project choice can still replace it.
    base = factory_config.validate(content + ROUTING)
    legacy = WORKFLOW + indent(LEGACY, "    ")
    flow, _ = contracts.resolve(repo, sha, base, portfolio=legacy)
    assert "routing" in flow and "release_check" not in flow
    (repo / "factory.yaml").write_text(legacy)
    flow, _ = contracts.resolve(repo, commit(repo), base, portfolio=portfolio)
    assert "routing" not in flow and "release_check" in flow
    assert result_routes.graph(flow)["stations"]["integration"]["next"]["completed"] == "complete"


def test_routing_allows_a_graph_without_linked_workflows(repo):
    # GIVEN a file policy and a probe that stop on conflict without starting a workflow
    inline = INLINE.split("      combine:")[0].replace("conflict: combine", "conflict: stop")
    (repo / "factory.yaml").write_text(WORKFLOW + inline)
    # WHEN resolving the Git snapshot THEN only the two required operations are present.
    flow, _ = contracts.resolve(repo, commit(repo), core.FLOW)
    assert set(flow["routing"]["stations"]) == {"touched", "merge_probe"}


@pytest.mark.parametrize(
    "change",
    [
        ("role: result", "role: review"),
        ("pass: {to: touched}", "pass: combine"),
        ("pass: {to: touched}", "pass: missing"),
        ("pass: {to: touched}", "pass: merge_probe"),
        ("pass: {to: touched}", "pass: {to: touched, if: true}"),
        ("uses: changed_files", "uses: shell"),
        ("uses: git_merge", "uses: git_merge\n        command: git push"),
        ("uses: git_merge", "uses: git_merge\n        role: review"),
        ("backend/**", "../backend/**"),
        ("backend/**", "/backend/**"),
        ("backend/**", ".git/config"),
        ("matched: merge_probe", "matched: touched"),
        ("matched: merge_probe", "matched: combine"),
        ("unmatched: publish", "unmatched: combine"),
        ("clean: publish", "clean: touched"),
        ("clean: publish", "clean: combine"),
        ("clean: publish", "clean: missing"),
        ("clean: publish", "clean: {to: [publish]}"),
        ("conflict: combine", "conflict: complete"),
        ("conflict: combine", "conflict: touched"),
        ("failed: stop", "failed: complete"),
        ("completed: complete", "completed: merge_probe"),
        ("workflow: integration", "workflow: feature"),
        ("merge_probe", "approval"),
        ("merge_probe", "publish"),
        ("combine", "deliver"),
        ("clean: publish, ", ""),
    ],
)
def test_invalid_station_routes_are_blocked_before_execution(change):
    # GIVEN a station patch WHEN previewing the line THEN no malformed or unsafe graph can run.
    with pytest.raises(ValueError):
        contracts.overlay(WORKFLOW + INLINE.replace(*change), core.FLOW)


def test_ambiguous_routes_and_missing_handoff_are_rejected():
    from textwrap import indent

    # GIVEN mixed legacy and new authoring forms, or no handoff, WHEN previewing THEN reject the rule.
    for extra in (LEGACY, ROUTING, "publish: {mode: none}"):
        with pytest.raises(ValueError, match="routing"):
            contracts.overlay(WORKFLOW + INLINE + indent(extra, "    "), core.FLOW)
    # Two distinct workflow invocations cannot select a unique continuation for a manual retry.
    extra = """
      probe_again: {uses: git_merge, on: {clean: stop, failed: stop, conflict: other}}
      other: {uses: workflow, workflow: integration, on: {completed: stop, failed: stop}}
"""
    with pytest.raises(ValueError, match="only once"):
        contracts.overlay(WORKFLOW + INLINE.replace("clean: publish", "clean: probe_again") + extra, core.FLOW)


def test_compare_project_skill_and_line_independently(repo):
    # GIVEN a project skill and a second, unused skill in the same project.
    interface = INTERFACE.replace(
        "resources:",
        "resources:\n  skills.policy: {path: review/SKILL.md}\n  skills.extra: {path: extra.md}",
    )
    (repo / "factory-interface.yaml").write_text(interface)
    (repo / "extra.md").write_text("Unused instructions")
    skill = repo / "review" / "SKILL.md"
    skill.parent.mkdir()
    skill.write_text("Check test results.")
    line = WORKFLOW.replace("review:\n", "review:\n        skills: [skills.policy]\n")
    (repo / "factory.yaml").write_text(line)
    baseline = commit(repo)

    # WHEN only the skill changes, then only the station's turn budget changes.
    skill.write_text("Check test results and missing scenarios.")
    new_skill = commit(repo)
    (repo / "factory.yaml").write_text(line.replace("agent_turns: 71", "agent_turns: 42"))
    new_line = commit(repo)

    # THEN replaying all three revisions from the latest checkout keeps the axes separate.
    a, first = contracts.resolve(repo, baseline, core.FLOW)
    b, second = contracts.resolve(repo, new_skill, core.FLOW)
    c, third = contracts.resolve(repo, new_line, core.FLOW)
    assert a == b
    assert first["skills"] == {"skills.policy": "Check test results."}
    assert second["skills"] == third["skills"] == {"skills.policy": skill.read_text()}
    assert second["actions"] == third["actions"]
    assert c["stations"]["review"]["agent_turns"] == 42
    assert b["stations"]["review"]["agent_turns"] == 71


def test_interface_migration_preserves_historical_runs(repo):
    current = repo / contracts.INTERFACE
    legacy = repo / contracts.LEGACY_INTERFACE
    current.rename(legacy)
    old = commit(repo)
    legacy.rename(current)
    new = commit(repo)
    legacy.write_text(INTERFACE)
    both = commit(repo)
    for sha in (old, new):
        assert contracts.resolve(repo, sha, core.FLOW)[1]["selected"] == ["setup.local", "checks.unit"]
    with pytest.raises(ValueError, match="two project contracts"):
        contracts.resolve(repo, both, core.FLOW)


def test_station_model_uses_default_or_explicit_provider(repo, monkeypatch):
    default = {"id": "default", "model": "base"}
    other = {"id": "other", "model": "base"}
    monkeypatch.setattr(model_registry, "all_providers", lambda: {"other": other})
    (repo / "factory.yaml").write_text(WORKFLOW + "        model: audit\n      implement: {provider_id: other, model: build}\n")
    portfolio = WORKFLOW + "        provider_id: other\n        model: inherited\n"
    flow, _ = contracts.resolve(repo, commit(repo), core.FLOW, portfolio=portfolio)
    chosen = model_registry.snapshot(flow, default)
    assert chosen["review"] == {**default, "model": "audit", "effort": "medium"}
    assert chosen["implement"] == {**other, "model": "build", "effort": "medium"}
    assert chosen["specify"]["model"] == "base"
    assert model_registry.snapshot(flow, other)["review"]["id"] == "other"
    assert chosen["review"]["id"] == "default"


@pytest.mark.parametrize("setting", ["model: ' '", "provider_id: other", "model: audit, provider_id: null",
                                     "model: audit, provider_id: missing"])
def test_invalid_station_provider(repo, monkeypatch, setting):
    monkeypatch.setattr(model_registry, "all_providers", lambda: {})
    (repo / "factory.yaml").write_text(WORKFLOW + f"      implement: {{{setting}}}\n")
    with pytest.raises(ValueError, match="(?i)model"):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_sandbox_snapshot_and_missing_runner(repo, monkeypatch):
    from windmill_factory.sandbox import policy

    # GIVEN inherited sandbox settings and one explicit opt-out
    (repo / "factory.yaml").write_text(WORKFLOW.replace(
        "    stations:", "    sandbox: {enabled: true, network: {mode: disabled}}\n    stations:"
    ).replace("      review:", "      review:\n        sandbox: {enabled: false}"))
    flow, harness = contracts.resolve(repo, commit(repo), core.FLOW)
    settings = policy(flow["sandbox"], flow["stations"]["verify"].get("sandbox", {}))
    assert settings["enabled"] and settings["network"]["mode"] == "disabled"
    assert not policy(flow["sandbox"], flow["stations"]["review"]["sandbox"])["enabled"]
    assert not policy(core.FLOW.get("sandbox", {}))["enabled"]
    # WHEN there is no bridge THEN the command cannot escape to the unsandboxed worker.
    monkeypatch.setenv("FACTORY_DATA", str(repo))
    with pytest.raises(RuntimeError, match="Sandbox runner unavailable"):
        worker.main({"stage": "verify", "workdir": str(repo), "command_timeout": 10,
                     "harness": harness, "sandbox": settings}, None)
    assert not (repo / "ready").exists()
    assert verify(repo, harness)["status"] == "pass"


@pytest.mark.parametrize("value", [
    "{enabled: 1}", "{image: '--privileged'}", "{network: {mode: online}}",
    "{network: {allow: ['https://example.com/path']}}", "{mounts: ['/']}",
])
def test_bad_sandbox_policy_stops_before_execution(repo, value):
    (repo / "factory.yaml").write_text(WORKFLOW.replace("      verify:", f"      verify:\n        sandbox: {value}"))
    with pytest.raises(ValueError, match="(?i)(sandbox|domain)"):
        contracts.resolve(repo, commit(repo), core.FLOW)
