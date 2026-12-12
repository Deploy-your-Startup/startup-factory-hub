"""Exercise the same Git → workflow → worker boundary as an order, without a model."""

import subprocess

import pytest

from windmill_factory import contracts, core, worker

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
    (tmp_path / "startup-interface.yaml").write_text(INTERFACE)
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
    (repo / "startup-interface.yaml").write_text("version: 9")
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
        ("startup-interface.yaml", None),
        ("startup-interface.yaml", INTERFACE.replace("policy.md", "../outside")),
        ("startup-interface.yaml", INTERFACE.replace("policy.md", "unknown.md")),
        ("startup-interface.yaml", INTERFACE.replace("checks.unit", "checks.other")),
        ("startup-interface.yaml", INTERFACE + "  checks.unit: {argv: [true]}\n"),
        ("startup-interface.yaml", INTERFACE + "  checks.extra: {argv: [echo]}\n"),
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
    with pytest.raises(ValueError, match="reguläre Datei"):
        contracts.resolve(repo, commit(repo), core.FLOW)


def test_failed_report_blocks_exit_zero(repo):
    # GIVEN an unsuccessful JUnit test WHEN the runner exits zero THEN verification still fails.
    path = repo / "test.py"
    path.write_text(path.read_text().replace('name="example"/>', 'name="example"><failure/></testcase>'))
    _, harness = contracts.resolve(repo, commit(repo), core.FLOW)
    assert verify(repo, harness)["status"] == "failed"
