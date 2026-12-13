"""Publish a single catalog edit against the exact revision imported by the Hub."""

import subprocess
import tempfile
from pathlib import Path

from . import core, project_registry
from .catalog_edit import edit


def change(connection, entry, remove):
    source, ref = connection["source"], connection["ref"]
    with tempfile.TemporaryDirectory(dir=core.DATA) as directory:

        def git(*args):
            return core.command(
                [
                    "git",
                    "-c",
                    "credential.helper=",
                    "-c",
                    "http.followRedirects=false",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "-C",
                    directory,
                    *args,
                ],
                env=core.git_auth_env(connection),
            )

        try:
            git("init", "-q")
            if ref == "HEAD":
                head = git("ls-remote", "--symref", "--", source, "HEAD").splitlines()[0]
                if not head.startswith("ref: refs/heads/"):
                    raise ValueError("Bitte einen beschreibbaren Branch wählen.")
                ref = head.split()[1]
            branch = ref if ref.startswith("refs/heads/") else "refs/heads/" + ref
            git("check-ref-format", branch)
            git("fetch", "--depth=1", "--no-tags", "--", source, branch)
            if git("rev-parse", "FETCH_HEAD") != connection["sha"]:
                raise ValueError("projects.yaml hat sich geändert. Bitte Projekte aktualisieren.")
            git("read-tree", "FETCH_HEAD")
            if not git("ls-files", "-s", "projects.yaml").startswith("100644 "):
                raise ValueError("projects.yaml muss eine reguläre Datei sein.")
            git("checkout-index", "--", "projects.yaml")
            path = Path(directory) / "projects.yaml"
            text = path.read_text()
            updated, original = edit(text, entry, remove)
            projects = project_registry.parse_projects(updated)
            if updated != text:
                path.write_text(updated)
                git("add", "--", "projects.yaml")
                message = "Remove startup from catalog" if remove else "Register startup in catalog"
                sha = git(
                    "-c",
                    "user.name=Factory Hub",
                    "-c",
                    "user.email=hub@factory.invalid",
                    "commit-tree",
                    git("write-tree"),
                    "-p",
                    "FETCH_HEAD",
                    "-m",
                    message,
                )
                options = (
                    []
                    if source.startswith("https://")
                    else ["--receive-pack=git -c receive.denyCurrentBranch=updateInstead receive-pack"]
                )
                git("push", *options, "--", source, sha + ":" + branch)
                connection["sha"] = sha
            return original, projects
        except (RuntimeError, subprocess.TimeoutExpired, OSError, IndexError):
            raise ValueError(
                "projects.yaml konnte nicht gespeichert werden. Branch, Schreibrechte und lokale Änderungen prüfen."
            ) from None
