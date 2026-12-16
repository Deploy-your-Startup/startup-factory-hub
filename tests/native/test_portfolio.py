"""Integration checks with a real hub, Git history and CLI."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
source = importlib.import_module("pilot.playbook")
prepare = importlib.import_module("windmill_factory.portfolio_prepare").prepare

PLAYBOOK = """
version: 1
workflows:
  feature:
    entry: preflight
    stations:
      preflight:
        uses: feature.prepare
        label: Read the brief
        crew: machine
        on:
          ready: {to: owner}
          failed: {to: stop}
      owner: {uses: factory.approval, label: Approve, crew: human}
      stop: {uses: factory.stop, label: Stop, crew: machine}
  discovery:
    entry: ideas
    stations:
      ideas: {uses: sprowi.discovery, label: Ideas, crew: ai, engine: claude, model: test-model}
"""


def test_import_and_pin(tmp_path):
    hub = tmp_path / "hub"
    project = hub / "projects/startups/cards"
    project.mkdir(parents=True)
    (hub / "projects.yaml").write_text("projects: [{name: cards}, {name: other}]\ntooling: [{name: tool}]")
    (hub / "factory.yaml").write_text(PLAYBOOK)
    (hub / "ideas").mkdir()
    (hub / "ideas/001-demo.md").write_text("# A proposal\n\n## Target\n\nnew-startup\n")
    (project / "factory.yaml").write_text(PLAYBOOK.replace("owner", "board"))
    data = tmp_path / "data"
    cli = [sys.executable, ROOT / "scripts/portfolio-pilot.py", "--hub", hub, "--playbook", hub / "factory.yaml", "--data", data, "import"]
    subprocess.run(cli, check=True)
    subprocess.run(cli, check=True)
    catalog = json.loads((data / "portfolio.json").read_text())
    assert [h["name"] for h in catalog["halls"]] == ["cards", "other"]
    assert catalog["halls"][0]["line"]["spine"] == ["preflight", "board"]
    assert catalog["halls"][1]["line"]["spine"] == ["preflight", "owner"]
    station = catalog["discovery"]["stations"]["ideas"]
    assert (station["engine"], station["model"]) == ("claude", "test-model")
    assert catalog["ideas"][0]["target"] == "new-startup"
    source.git(project, "init", "-q")
    source.git(project, "add", ".")
    source.git(project, "-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "base")
    (project / "factory-interface.yaml").write_text("version: 1\nactions: {}")
    line, args = source.inputs(project, "HEAD", PLAYBOOK.encode(), "A brief")
    assert args["interface"] is None
    assert prepare(args)["outcome"] == "failed"
    assert line["stations"]["preflight"]["on"]["ready"]["to"] == "board"
    (project / "factory.yaml").write_text(PLAYBOOK.replace("to: owner", "to: missing"))
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(cli, check=True, capture_output=True)
    assert json.loads((data / "portfolio.json").read_text()) == catalog


def test_native_portfolio_keeps_discovery(tmp_path):
    # GIVEN native overlays WHEN importing a portfolio THEN discovery and brief preview remain available.
    project = tmp_path / "projects/startups/example"
    project.mkdir(parents=True)
    (tmp_path / "projects.yaml").write_text("projects: [{name: example}]")
    for folder in (tmp_path, project):
        (folder / "factory.yaml").write_text(
            "version: 1\nextends: hub\nworkflows: {feature: {stations: {verify: {checks: [checks.test]}}}}"
        )
    data = tmp_path / "data"
    subprocess.run(
        [sys.executable, ROOT / "scripts/portfolio-pilot.py", "--hub", tmp_path, "--data", data, "import"],
        check=True,
    )
    catalog = json.loads((data / "portfolio.json").read_text())
    assert catalog["halls"][0]["name"] == "example"
    assert catalog["discovery"]["entry"] == "research"


def test_research_options(tmp_path):
    # GIVEN a portfolio focus and a startup override WHEN imported THEN the opt-out survives.
    (tmp_path / "projects.yaml").write_text("projects: [{name: demo}, {name: other}]")
    project = tmp_path / "projects/startups/demo"
    project.mkdir(parents=True)
    config = project / "factory.yaml"
    base = "version: 1\nextends: hub\nworkflows:\n  feature: {}\n  discovery:\n"
    config.write_text(base + "    enabled: false")
    raw = (base + "    focus: retention").encode()
    result = source.portfolio(tmp_path, raw)
    assert result["halls"][0]["research"] == {
        "enabled": False, "focus": "retention", "outputs": {"ideas": "idea"}
    }
    assert result["halls"][1]["research"]["enabled"]
    # WHEN a startup tries to grant a write path THEN refuse the contract.
    config.write_text(base + "    outputs: {ideas: ../outside}")
    with pytest.raises(ValueError):
        source.portfolio(tmp_path, raw)


def test_reviewed_import(tmp_path):
    # GIVEN an original delivery and a reviewer edit on a Git branch
    from uuid import uuid4

    from windmill_factory.ideas import history

    hub, data = tmp_path / "hub", tmp_path / "data"
    (hub / "ideas").mkdir(parents=True)
    (hub / "factory.yaml").write_text(PLAYBOOK)
    (hub / "projects.yaml").write_text("projects: []")

    def git(*args):
        return source.git(hub, *args).decode().strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Reviewer")
    git("config", "user.email", "review@example.invalid")
    git("config", "commit.gpgsign", "false")
    git("add", ".")
    git("commit", "-qm", "base")
    git("switch", "-c", "cards")
    card = hub / "ideas/001-demo.md"
    card.write_text("# First version\n")
    git("add", ".")
    git("commit", "-qm", "discovery")
    job = str(uuid4())
    run = dict(job=job, outcome="passed", commit=git("rev-parse", "HEAD"),
               outputs=[{"file": card.name, "digest": source.digest(card.read_bytes())}])
    (data / "discovery-runs").mkdir(parents=True)
    receipt = data / "discovery-runs" / (job + ".json")
    receipt.write_text(json.dumps(run))
    card.write_text("# Reviewed version\n")
    git("commit", "-qam", "review")
    git("switch", "main")
    git("merge", "--no-ff", "cards", "-m", "accept")
    merge = git("rev-parse", "HEAD")
    cli = [sys.executable, ROOT / "scripts/portfolio-pilot.py", "--hub", hub, "--data", data,
           "import", "--reviewed", job, merge]
    # WHEN a dirty card or a non-merge is submitted THEN leave the receipt alone.
    card.write_text("# Local change\n")
    assert subprocess.run(cli, capture_output=True).returncode
    git("restore", "ideas/001-demo.md")
    assert subprocess.run(cli[:-1]+[run["commit"]], capture_output=True).returncode
    assert "review" not in history(data)[0]
    # WHEN the matching merge is imported THEN retain both immutable identities.
    subprocess.run(cli, check=True)
    assert history(data)[0]["review"]["outputs"][0]["digest"] == source.digest(card.read_bytes())
    assert json.loads(receipt.read_text()) == run


def test_registry_import_needs_no_workspace_factory_yaml(tmp_path):
    # GIVEN a registry-only workspace WHEN importing THEN the built-in pilot works
    # and an obsolete workspace process file cannot silently change the import.
    (tmp_path / "projects.yaml").write_text("projects: [{name: example}]")
    data = tmp_path / "data"
    cli = [sys.executable, ROOT / "scripts/portfolio-pilot.py", "--hub", tmp_path, "--data", data, "import"]
    subprocess.run(cli, check=True)
    before = json.loads((data / "portfolio.json").read_text())
    assert not (tmp_path / "factory.yaml").exists()
    (tmp_path / "factory.yaml").write_text("obsolete: [invalid yaml")
    subprocess.run(cli, check=True)
    assert json.loads((data / "portfolio.json").read_text()) == before
