"""Register the portfolio with the same project and Factory operations as the UI."""

import argparse
import getpass
import hashlib
import json
import importlib
import os
import re
import subprocess
import sys
import tempfile
import webbrowser
from functools import partial
from pathlib import Path
from urllib.parse import urlencode

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
data = ROOT / ".local/compose"
os.environ["FACTORY_DATA"] = str(data)
os.environ.pop("BASE_INTERNAL_URL", None)
core = importlib.import_module("windmill_factory.core")
actions = importlib.import_module("windmill_factory.actions")
factories = importlib.import_module("windmill_factory.factories")


def url(repo):
    source = repo.removesuffix(".git").replace("git@github.com:", "https://github.com/")
    if not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", source):
        raise ValueError("Expected a GitHub repository without credentials")
    return source + ".git"


def token_for(owner, tokens, *, artifacts_only=False):
    if owner not in tokens:
        token = os.environ.get("FACTORY_GITHUB_TOKEN")
        if not token:
            params = {"name": "Startup Factory", "target_name": owner, "contents": "write"}
            print(f"Authorize a GitHub token for {owner}.")
            if not artifacts_only:
                params.update(pull_requests="write", actions="read")
                print(
                    "Select your startup repositories. Grant Contents and Pull requests: write "
                    "for automatic PRs and Actions: read to check CI runs."
                )
            if not sys.stdin.isatty():
                raise ValueError("Open onboarding in a terminal to authorize private repositories.")
            webbrowser.open("https://github.com/settings/personal-access-tokens/new?" + urlencode(params))
            token = getpass.getpass("GitHub token (hidden): ").strip()
        if not token:
            raise ValueError("GitHub access is required. Rerun onboarding to continue.")
        tokens[owner] = token
    return tokens[owner]


def github_access(source, previous, tokens):
    owner = source.split("/")[3]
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
    return token


def local_checkout(hub, row):
    parent = (hub / "projects/startups").resolve()
    checkout = (parent / row["name"]).resolve()
    if checkout.parent != parent or not (checkout / ".git").exists():
        raise ValueError(f"{row['name']}: expected a checkout directly under projects/startups")
    remote = core.git(checkout, "remote", "get-url", "origin")
    if url(remote).lower() != url(row["repo"]).lower():
        raise ValueError(f"{row['name']}: checkout origin differs from projects.yaml")
    return str(checkout)


def register(row, tokens, checkout=None):
    name, source = row["name"], checkout or url(row["repo"])
    projects = core.all_items("projects")
    named = [f for f in core.all_items("factories") if f["name"] == name]
    ref = row.get("ref", "HEAD")
    if checkout is None and len(named) == 1 and named[0].get("project_id"):
        # A mounted checkout can be visible only to the worker. Reuse the
        # origin verified at registration, but never change the Factory binding.
        linked = next((p for p in projects if p["id"] == named[0]["project_id"]), None)
        if (
            linked and Path(linked["source"]).is_absolute()
            and linked.get("catalog_source")
            and url(linked["catalog_source"]).lower() == source.lower()
            and linked.get("ref", "HEAD") == ref
        ):
            checkout = source = linked["source"]
    matches = [
        p
        for p in projects
        if p["source"] == source
        or (checkout is None and p["source"].removesuffix(".git").lower() == source[:-4].lower())
    ]
    if len(named) == 1 and named[0].get("project_id"):
        matches = [p for p in matches if p["id"] == named[0]["project_id"]]
    if len(matches) > 1 or len(named) > 1:
        raise ValueError(f"{name}: ambiguous existing registration")
    project = matches[0] if matches else None
    if named and named[0].get("project_id") not in (None, project and project["id"]):
        raise ValueError(f"{name}: Factory already connected to another repository")
    if project and project["name"] != name:
        raise ValueError(f"{name}: repository already registered as {project['name']}")
    previous = (project or {}).get("git_token") or ""
    token = github_access(source, previous, tokens) if checkout is None else ""
    if project and checkout is None and token != previous:
        core.put("projects", project["id"], project | {"git_token": token})
    if project:
        if named and not named[0].get("project_id"):
            factories.update(named[0]["id"], name, project["id"])
        elif not any(f.get("project_id") == project["id"] for f in core.all_items("factories")):
            factories.create(name, project["id"])
    else:
        value = actions.Project(
            name=name, source=source, ref=ref, git_token=token, factory_id=named[0]["id"] if named else None
        )
        if checkout is None:
            actions.project(value)
        else:
            # local_checkout verified the origin against the owner registry.
            # Keep reads on the mounted checkout and never resolve a registry token.
            core.save_project(value.model_dump() | {"catalog_source": url(row["repo"])})
    core.store.invalidate()
    persisted = [
        p
        for p in core.all_items("projects")
        if p["source"] == source or (project and p["id"] == project["id"])
    ]
    if (
        len(persisted) != 1
        or not persisted[0].get("sha")
        or not any(f.get("project_id") == persisted[0]["id"] for f in core.all_items("factories"))
    ):
        raise RuntimeError(f"{name}: repository and Factory connection could not be verified")
    print(f"Connected {name} · {source}", flush=True)


def save_binding(hub, port, local_checkouts):
    """Keep the per-portfolio CLI binding in the owner's application data."""
    hub = str(hub.resolve())
    folder = Path.home() / ".local/share/startup/factory-bindings"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / (hashlib.sha256(hub.encode()).hexdigest() + ".json")
    with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as pending:
        json.dump(
            {"hub": hub, "checkout": str(ROOT), "port": port, "local_checkouts": local_checkouts}, pending
        )
    os.replace(pending.name, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub", type=Path, required=True)
    parser.add_argument("--playbook", type=Path)
    parser.add_argument("--artifact-storage", type=json.loads)
    parser.add_argument("--port", type=int, default=8787, help="Local Hub HTTP port")
    parser.add_argument(
        "--local-checkouts", action="store_true", help="Use checkouts mounted at the same path on the workers"
    )
    args = parser.parse_args()
    os.environ["WM_BASE_URL"] = f"http://127.0.0.1:{args.port}"
    os.environ["WM_TOKEN"] = (data / "native-admin-token").read_text().strip()
    os.environ.update(
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_ASKPASS="/usr/bin/false",
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0="credential.helper",
        GIT_CONFIG_VALUE_0="",
    )
    catalog = yaml.safe_load((args.hub / "projects.yaml").read_text())
    entries = catalog["projects"]
    sources = [url(row["repo"]).lower() for row in entries]
    if len(set(sources)) != len(entries):
        raise ValueError("Multiple registry entries refer to the same GitHub repository")
    with core.store.FileLock(data / "portfolio-onboard.lock"):
        target = data / "review-evidence.json"
        own = {url(row["repo"]).lower().removeprefix("https://github.com/").removesuffix(".git"): row["evidence_repo"]
               for row in entries if row.get("evidence_repo")}
        if catalog.get("evidence_repo") or own:
            with tempfile.NamedTemporaryFile(mode="w", dir=data, delete=False) as pending:
                json.dump({"evidence_repo": catalog.get("evidence_repo"), "projects": own}, pending)
            os.replace(pending.name, target)
        else:
            target.unlink(missing_ok=True)
        from windmill_factory import github_artifacts
        tokens = {}
        if args.artifact_storage and args.artifact_storage.get("type") == "github":
            print("Include the private factory-artifacts repository when authorizing the Factory token.")
        for row in entries:
            register(row, tokens, local_checkout(args.hub, row) if args.local_checkouts else None)
        github_artifacts.configure(args.artifact_storage, tokens, partial(token_for, artifacts_only=True))
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/portfolio-pilot.py"),
                "--hub",
                str(args.hub),
                "--playbook",
                str(args.playbook or ROOT / "pilot/portfolio.yaml"),
                "import",
            ],
            check=True,
        )
        save_binding(args.hub, args.port, args.local_checkouts)


if __name__ == "__main__":
    main()
