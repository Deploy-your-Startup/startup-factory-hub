"""Catalog parsing and credential boundaries; Git reads use real committed repositories."""

import json
import subprocess

import pytest
import yaml

from windmill_factory import core, project_registry


def test_registry_reads_only_projects_and_keeps_catalog_order():
    result = project_registry.parse_projects(
        "projects:\n"
        "  - {name: panda-puff, repo: 'https://example.invalid/panda-puff.git'}\n"
        "  - {name: GeldSpur, repo: 'https://example.invalid/geldspur.git', ref: main}\n"
        "tooling:\n  - {name: cli, repo: 'https://example.invalid/cli.git'}\n"
    )
    assert result == [
        {"name": "panda-puff", "source": "https://example.invalid/panda-puff.git", "ref": "HEAD"},
        {"name": "GeldSpur", "source": "https://example.invalid/geldspur.git", "ref": "main"},
    ]


@pytest.mark.parametrize(
    "document",
    [
        {},
        {"projects": {}},
        {"projects": [None]},
        {"projects": [{"name": "", "repo": "https://example.invalid/a.git"}]},
        {"projects": [{"name": "a", "repo": "https://user:secret@example.invalid/a.git"}]},
        {"projects": [{"name": "a", "repo": "https://example.invalid/a.git?token=secret"}]},
        {"projects": [{"name": "a", "repo": "git@example.invalid:a.git"}]},
        {"projects": [{"name": "a", "repo": "https://example.invalid/a.git", "ref": "--upload-pack=x"}]},
        {
            "projects": [
                {"name": "a", "repo": "https://example.invalid/a.git"},
                {"name": "A", "repo": "https://example.invalid/b.git"},
            ]
        },
        {
            "projects": [
                {"name": "a", "repo": "https://example.invalid/a.git"},
                {"name": "b", "repo": "https://example.invalid/a"},
            ]
        },
    ],
)
def test_invalid_registry_is_rejected_before_import(document):
    with pytest.raises(ValueError):
        project_registry.parse_projects(yaml.safe_dump(document))


def test_parse_errors_do_not_echo_potential_secrets():
    with pytest.raises(ValueError) as error:
        project_registry.parse_projects("projects: [private-secret: [")
    assert "private-secret" not in str(error.value)


def test_empty_registry_is_valid_and_oversized_registry_is_rejected():
    assert project_registry.parse_projects("projects: []") == []
    with pytest.raises(ValueError, match="256 KiB"):
        project_registry.parse_projects("#" * (project_registry.MAX_BYTES + 1))


def test_git_sync_reads_commits_and_fetches_updates_without_touching_source(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()

    def git(*args):
        return subprocess.check_output(
            ["git", "-C", str(source), *args], text=True, stderr=subprocess.DEVNULL
        ).strip()

    git("init", "-b", "main")
    git("config", "user.name", "Registry test")
    git("config", "user.email", "test@example.invalid")
    file = source / "projects.yaml"
    file.write_text("projects: [{name: First, repo: 'https://example.invalid/first.git'}]\n")
    git("add", "projects.yaml")
    git("commit", "-m", "First catalog")
    monkeypatch.setattr(core, "DATA", tmp_path / "data")
    connection = {"source": str(source), "ref": "main", "git_token": ""}
    first, projects = project_registry.read_projects(connection)
    assert [p["name"] for p in projects] == ["First"]
    file.write_text("projects: [{name: Second, repo: 'https://example.invalid/second.git'}]\n")
    assert project_registry.read_projects(connection)[0] == first
    git("add", "projects.yaml")
    git("commit", "-m", "Updated catalog")
    second, projects = project_registry.read_projects(connection)
    assert second != first
    assert [p["name"] for p in projects] == ["Second"]
    assert git("status", "--porcelain") == ""
    file.unlink()
    git("add", "projects.yaml")
    git("commit", "-m", "Remove catalog")
    with pytest.raises(ValueError, match="projects.yaml"):
        project_registry.read_projects(connection)


@pytest.mark.parametrize(
    "catalog,source,expected",
    [
        ("https://example.invalid/catalog.git", "https://example.invalid/app.git", "registry-secret"),
        ("https://example.invalid/catalog.git", "https://other.invalid/app.git", ""),
        ("https://example.invalid/catalog.git", "https://example.invalid:8443/app.git", ""),
        ("/local/catalog", "https://example.invalid/app.git", ""),
    ],
)
def test_registry_token_is_scoped_to_its_origin(monkeypatch, catalog, source, expected):
    records = {
        ("factories", "factory"): {"registry": {"active": True, "source": source}},
        ("settings", "project_registry"): {"source": catalog, "git_token": "registry-secret"},
    }
    monkeypatch.setattr(core, "get", lambda table, key: records.get((table, key)))
    assert project_registry.project_token("factory", source) == expected
    assert project_registry.project_token("factory", "https://elsewhere.invalid/app.git") == ""


def test_public_registry_never_contains_access_token():
    result = project_registry.public(
        {"source": "https://example.invalid/catalog.git", "git_token": "registry-secret", "projects": []}
    )
    assert result["has_git_token"]
    assert "registry-secret" not in json.dumps(result)
