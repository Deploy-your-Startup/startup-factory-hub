"""Register the portfolio with the same project and Factory operations as the UI."""

import argparse
import getpass
import importlib
import os
import re
import subprocess
import sys
import webbrowser
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
data = ROOT / ".local/compose"
os.environ.update(FACTORY_DATA=str(data), WM_BASE_URL="http://127.0.0.1:8787")
os.environ.pop("BASE_INTERNAL_URL", None)
core = importlib.import_module("windmill_factory.core")
actions = importlib.import_module("windmill_factory.actions")
factories = importlib.import_module("windmill_factory.factories")


def url(repo):
    source = repo.removesuffix(".git").replace("git@github.com:", "https://github.com/")
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", source):
        raise ValueError("Expected a GitHub repository without credentials")
    return source + ".git"


def token_for(owner, tokens):
    if owner not in tokens:
        token = os.environ.get("FACTORY_GITHUB_TOKEN")
        if not token:
            print(
                f"Authorize a GitHub token for {owner}. Select your startup repositories and Contents: read."
            )
            if not sys.stdin.isatty():
                raise ValueError("Open onboarding in a terminal to authorize private repositories.")
            webbrowser.open(
                "https://github.com/settings/personal-access-tokens/new?name=Startup+Factory&contents=read&target_name="
                + owner
            )
            token = getpass.getpass("GitHub token (hidden): ").strip()
        if not token:
            raise ValueError("GitHub access is required. Rerun onboarding to continue.")
        tokens[owner] = token
    return tokens[owner]


def register(row, tokens):
    name, source = row["name"], url(row["repo"])
    projects = core.all_items("projects")
    matches = [p for p in projects if p["source"].removesuffix(".git").lower() == source[:-4].lower()]
    named = [f for f in core.all_items("factories") if f["name"] == name]
    if len(named) == 1 and named[0].get("project_id"):
        matches = [p for p in matches if p["id"] == named[0]["project_id"]]
    if len(matches) > 1 or len(named) > 1:
        raise ValueError(f"{name}: ambiguous existing registration")
    project = matches[0] if matches else None
    if named and named[0].get("project_id") not in (None, project and project["id"]):
        raise ValueError(f"{name}: Factory already connected to another repository")
    if project and project["name"] != name:
        raise ValueError(f"{name}: repository already registered as {project['name']}")
    owner = source.split("/")[3]
    previous = (project or {}).get("git_token") or ""
    candidates = dict.fromkeys((previous, tokens.get(owner, "")))
    for token in candidates:
        try:
            core.command(
                ["git", "ls-remote", "--exit-code", source, "HEAD"],
                env=core.git_auth_env({"git_token": token}),
            )
            break
        except RuntimeError:
            continue
    else:
        tokens.pop(owner, None)
        token = token_for(owner, tokens)
        core.command(
            ["git", "ls-remote", "--exit-code", source, "HEAD"], env=core.git_auth_env({"git_token": token})
        )
    if token:
        tokens[owner] = token
    if project and token != previous:
        core.put("projects", project["id"], project | {"git_token": token})
    if project:
        if named and not named[0].get("project_id"):
            factories.update(named[0]["id"], name, project["id"])
        elif not any(f.get("project_id") == project["id"] for f in core.all_items("factories")):
            factories.create(name, project["id"])
    else:
        actions.project(
            actions.Project(
                name=name, source=source, git_token=token, factory_id=named[0]["id"] if named else None
            )
        )
    print(f"Connected {name} · {source}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--playbook", type=Path, required=True)
    args = parser.parse_args()
    os.environ["WM_TOKEN"] = (data / "native-admin-token").read_text().strip()
    os.environ.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_ASKPASS="/usr/bin/false",
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="credential.helper",
        GIT_CONFIG_VALUE_0="",
    )
    entries = yaml.safe_load((args.hub / "projects.yaml").read_text())["projects"]
    sources = [url(row["repo"]).lower() for row in entries]
    if len(set(sources)) != len(entries):
        raise ValueError("Multiple registry entries refer to the same GitHub repository")
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts/portfolio-pilot.py"),
            "--hub",
            str(args.hub),
            "--playbook",
            str(args.playbook),
            "import",
        ],
        check=True,
    )
    with core.store.FileLock(data / "portfolio-onboard.lock"):
        tokens = {}
        for row in entries:
            register(row, tokens)


if __name__ == "__main__":
    main()
