"""Check whether two pinned results can be merged without a checkout."""

import os
import re
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path
from tempfile import TemporaryDirectory

_OID = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
_FAILED = "Git konnte die geprüften Ergebnisse nicht vergleichen."


def _git(repo, *args, objects=None):
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_OPTIONAL_LOCKS": "0",
    }
    if objects is not None:
        env["GIT_OBJECT_DIRECTORY"] = str(objects)
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(repo),
            "-c",
            f"safe.directory={repo}",
            "-c",
            "merge.renames=true",
            *args,
        ],
        capture_output=True,
        check=False,
        timeout=120,
        env=env,
    )
    if result.returncode != 0 and not (objects is not None and result.returncode == 1):
        raise ValueError(_FAILED)
    return result


def compare(repo, base_sha, one, two):
    """Return sorted Git conflict paths, or raise if the pinned comparison cannot run."""
    commits = []
    for source in (one, two):
        sha = source.get("sha") if isinstance(source, dict) else None
        if (
            not isinstance(base_sha, str)
            or not _OID.fullmatch(base_sha)
            or not isinstance(sha, str)
            or not _OID.fullmatch(sha)
            or source.get("base_sha") != base_sha
            or sha in commits
        ):
            raise ValueError("Die Vergleichsergebnisse benötigen zwei Liefercommits derselben Git-Basis.")
        commits.append(sha)

    try:
        commits.sort()
        for sha in commits:
            parentage = _git(repo, "rev-list", "--parents", "-n", "1", sha, "--").stdout.decode().split()
            if parentage != [sha, base_sha]:
                raise ValueError("Ein Liefercommit hat eine abweichende Git-Basis.")
        alternate = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects").stdout
        if not alternate.endswith(b"\n") or b"\n" in alternate[:-1]:
            raise ValueError(_FAILED)
        # Git writes a merge tree even during a clean comparison. Keep those objects off the mirror.
        with TemporaryDirectory(prefix="factory-release-check-") as temporary:
            objects = Path(temporary)
            (objects / "info").mkdir()
            (objects / "info" / "alternates").write_bytes(alternate)
            result = _git(
                repo,
                "merge-tree",
                "--write-tree",
                "--name-only",
                "--no-messages",
                "-z",
                *commits,
                objects=objects,
            )
        if not result.stdout.endswith(b"\0"):
            raise ValueError(_FAILED)
        tree, *paths, _ = result.stdout.decode().split("\0")
        if not _OID.fullmatch(tree) or not all(paths) or bool(paths) != bool(result.returncode):
            raise ValueError(_FAILED)
        return sorted(set(paths))
    except (OSError, subprocess.SubprocessError, UnicodeError) as error:
        raise ValueError(_FAILED) from error


def changed_files(repo, source, paths):
    """Match the pinned diff, including both names of moves and literal whitespace in paths."""
    base, sha = source["base_sha"], source["sha"]
    if not (_OID.fullmatch(base) and _OID.fullmatch(sha)):
        raise ValueError(_FAILED)
    try:
        if _git(repo, "rev-list", "--parents", "-n", "1", sha, "--").stdout.decode().split() != [sha, base]:
            raise ValueError("Ein Liefercommit hat eine abweichende Git-Basis.")
        diff = _git(repo, "diff", "--no-renames", "--name-only", "-z", base, sha, "--").stdout
        if not diff.endswith(b"\0"):
            raise ValueError(_FAILED)
        names = diff[:-1].decode().split("\0")
        return [name for name in names if any(fnmatchcase(name, pattern) for pattern in paths)]
    except (OSError, subprocess.SubprocessError, UnicodeError) as error:
        raise ValueError(_FAILED) from error
