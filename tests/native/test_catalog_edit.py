"""Real owner checkout and imported Git branch lifecycle."""

import subprocess
import time

import pytest
import yaml

from windmill_factory import core, local_catalog, project_registry, registry_git
from windmill_factory.portfolio_storage import read

TEXT = """# Owner
projects:
  - name: first
    repo: git@github.com:example/first.git
    deployed: true
    url: example.invalid
    kubectl_context: primary

# Keep tools intact
tooling:
  - name: tool
    repo: git@github.com:example/tool.git
"""
NEW = {"name": "second", "repo": "https://github.com/example/second.git"}


def test_branch_roundtrip_and_conflicts(tmp_path, monkeypatch):
    # GIVEN a real Git catalog with owner metadata and SSH addresses
    source = tmp_path / "source"
    source.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", source, *args], text=True).strip()

    git("init", "-b", "main")
    git("config", "user.name", "Registry test")
    git("config", "user.email", "test@example.invalid")
    path = source / "projects.yaml"
    path.write_text(TEXT)
    git("add", "projects.yaml")
    git("commit", "-m", "Catalog")
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    connection = {"source": str(source), "ref": "HEAD", "git_token": ""}
    connection["sha"], projects = project_registry.read_projects(connection)
    assert projects[0]["source"] == "https://github.com/example/first.git"
    stale = connection.copy()
    # WHEN registering and removing THEN a fresh fetch observes both and only that file changes
    registry_git.change(connection, NEW, False)
    assert project_registry.read_projects(connection)[1][1]["name"] == "second"
    with pytest.raises(ValueError, match="refresh"):
        registry_git.change(stale, NEW, True)
    path.write_text(path.read_text() + "# unsaved\n")
    with pytest.raises(ValueError, match="write access"):
        registry_git.change(connection, NEW, True)
    assert "# unsaved" in path.read_text()
    path.write_text(git("show", "HEAD:projects.yaml") + "\n")
    registry_git.change(connection, NEW, True)
    assert path.read_text() == TEXT
    first = yaml.safe_load(TEXT)["projects"][0]
    archived, remaining = registry_git.change(connection, first, True)
    assert not remaining and archived == first
    registry_git.change(connection, archived, False)
    assert yaml.safe_load(path.read_text()) == yaml.safe_load(TEXT)
    assert git("status", "--porcelain") == ""


@pytest.mark.parametrize("text", [TEXT, yaml.safe_dump(yaml.safe_load(TEXT))])
def test_local_portfolio_roundtrip(tmp_path, text):
    # GIVEN an owner portfolio WHEN archived THEN both the file and published board lose the entry
    data = tmp_path / "data"
    path = tmp_path / "projects.yaml"
    path.write_text(text)
    (tmp_path / "ideas").mkdir()
    local_catalog.publish(tmp_path, data, text)
    assert not (tmp_path / "factory.yaml").exists()
    # Obsolete workspace YAML must not change later registry edits.
    (tmp_path / "factory.yaml").write_text("obsolete: [invalid yaml")
    (hall,) = read(data / "portfolio.json")["halls"]

    def change(entry, remove):
        return local_catalog.process(
            tmp_path, data, {"entry": entry, "remove": remove, "archive": True, "expires": time.time() + 10}
        )

    with pytest.raises(ValueError):
        change({**hall, "repo_hash": "stale"}, True)
    assert path.read_text() == text
    saved = change(hall, True)
    assert not yaml.safe_load(path.read_text())["projects"]
    assert not read(data / "portfolio.json")["halls"]
    # WHEN restored and extended THEN deployment metadata and tooling survive a reimport
    change(saved, False)
    change(NEW, False)
    local_catalog.publish(tmp_path, data, path.read_text())
    assert [h["name"] for h in read(data / "portfolio.json")["halls"]] == ["first", "second"]
    expected = yaml.safe_load(TEXT)
    expected["projects"].append(NEW)
    assert yaml.safe_load(path.read_text()) == expected


def test_mounted_repository_uses_github_identity_for_local_catalog(tmp_path):
    from windmill_factory import lifecycle

    # GIVEN the worker reads from a local checkout of the owner's SSH repository
    root = tmp_path / "projects/startups/first"
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", root], check=True)
    subprocess.run(["git", "-C", root, "remote", "add", "origin", "git@github.com:example/first.git"], check=True)
    (tmp_path / "projects.yaml").write_text(TEXT)
    (tmp_path / "ideas").mkdir()
    project = {"name": "first", "source": str(root), "catalog_source": "https://github.com/example/first.git"}
    # WHEN the existing portfolio is registered twice
    for _ in range(2):
        local_catalog.process(tmp_path, tmp_path / "data", {
            "entry": lifecycle.project_entry(project), "remove": False, "expires": time.time() + 10,
        })
    # THEN the YAML stays byte-identical and no local path becomes a registry URL.
    assert (tmp_path / "projects.yaml").read_text() == TEXT
    assert project["source"] == str(root)
    assert len(read(tmp_path / "data/portfolio.json")["halls"]) == 1
