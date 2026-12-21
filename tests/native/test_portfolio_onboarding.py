"""Exercise the onboarding prompt without opening GitHub or using a real token."""

import getpass
import runpy
import sys
import webbrowser
from urllib.parse import parse_qs, urlsplit

import pytest

from windmill_factory import core


def test_private_project_authorization(monkeypatch, capsys, tmp_path):
    # GIVEN a private Git remote that cannot be read with the saved credentials
    monkeypatch.setenv("FACTORY_DATA", str(tmp_path))
    monkeypatch.delenv("BASE_INTERNAL_URL", raising=False)
    onboarding = runpy.run_path(str(core.ROOT / "scripts/onboard-portfolio.py"))
    monkeypatch.delenv("FACTORY_GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "synthetic-token")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")

    # WHEN Git fails and onboarding opens the authorization form
    with pytest.raises(RuntimeError):
        onboarding["github_access"]("https://github.com/example/private.git", "", {})

    # THEN only the two publication permissions are writable
    form = urlsplit(opened.pop())
    assert form.hostname == "github.com"
    assert form.path == "/settings/personal-access-tokens/new"
    assert parse_qs(form.query) == {
        "name": ["Startup Factory"],
        "target_name": ["example"],
        "contents": ["write"],
        "pull_requests": ["write"],
        "actions": ["read"],
    }
    output = capsys.readouterr().out
    assert "Actions: read" in output
    assert "synthetic-token" not in output

    # A separate artifact account only needs to store files.
    onboarding["token_for"]("archive", {}, artifacts_only=True)
    assert parse_qs(urlsplit(opened.pop()).query) == {
        "name": ["Startup Factory"],
        "target_name": ["archive"],
        "contents": ["write"],
    }
