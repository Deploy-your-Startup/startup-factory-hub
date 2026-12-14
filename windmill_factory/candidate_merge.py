"""Compose verified delivery commits in a detached integration checkout."""

import fnmatch
import os
import re
import subprocess

from windmill_factory import write_policy

_OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_FILE_MODES = {b"000000", b"100644", b"100755"}
_MARKER = re.compile(rb"(?:<{7,}|\|{7,}|>{7,})(?: [^\r\n]*)?\r?$")
_DIVIDER = re.compile(rb"={7,}\r?$")
_COMPOSITION_IDENTITY = {
    "GIT_AUTHOR_NAME": "Startup Factory",
    "GIT_AUTHOR_EMAIL": "factory@localhost",
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    "GIT_COMMITTER_NAME": "Startup Factory",
    "GIT_COMMITTER_EMAIL": "factory@localhost",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
}


def _git(work, *args, allow=(), env=None):
    result = subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(work),
            "-c",
            "safe.directory=" + str(work),
            "-c",
            "core.protectHFS=true",
            "-c",
            "core.protectNTFS=true",
            "-c",
            "merge.conflictStyle=merge",
            "-c",
            "merge.renames=true",
            *args,
        ],
        capture_output=True,
        check=False,
        timeout=120,
        env={
            **os.environ,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ATTR_NOSYSTEM": "1",
            **(env or {}),
        },
    )
    if result.returncode not in (0, *allow):
        raise ValueError(f"Git konnte die Integration nicht vorbereiten ({args[0]}).")
    return result


def _records(output):
    return output.split(b"\0")[:-1]


def _valid_oid(value):
    return isinstance(value, str) and _OID.fullmatch(value)


def _path(raw):
    try:
        return raw.decode()
    except UnicodeError as error:
        raise ValueError("Ein Integrationspfad ist kein UTF-8-Text.") from error


def _internal(path, run):
    lowered = path.casefold()
    spec = run["spec_path"].casefold()
    return lowered in (".factory", spec) or lowered.startswith((".factory/", spec + "/"))


def _check_path(path, run, allowed):
    root = path.split("/", 1)[0]
    if (
        _internal(path, run)
        or write_policy.protected(path, run)
        or (root != root.casefold() and write_policy.protected(path.casefold(), run))
        or any(part.casefold() == ".git" for part in path.split("/"))
        or not any(fnmatch.fnmatchcase(path, pattern) for pattern in allowed)
    ):
        raise ValueError("Unzulässige Datei bei der Integration: " + path)


def _validate_diff(work, run, allowed, *revisions):
    output = _git(work, "diff", "--raw", "--no-renames", "-z", *revisions, "--").stdout
    entries = iter(_records(output))
    files = []
    for metadata, raw in zip(entries, entries, strict=True):
        path = _path(raw)
        _check_path(path, run, allowed)
        old, new, *_ = metadata.removeprefix(b":").split()
        if old not in _FILE_MODES or new not in _FILE_MODES:
            raise ValueError("Nur reguläre Dateien können integriert werden: " + path)
        files.append(path)
    return sorted(files)


def _inputs(work, run, allowed):
    inputs = run.get("run_inputs")
    base = run["base_sha"]
    if not isinstance(inputs, list) or len(inputs) < 2 or not _valid_oid(base):
        raise ValueError("Die Integration benötigt mindestens zwei geprüfte Ergebnisse und eine Git-Basis.")
    ids, commits = set(), []
    for item in inputs:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("run_id"), str)
            or not item["run_id"]
            or not isinstance(item.get("title"), str)
            or not _valid_oid(item.get("sha"))
            or not _valid_oid(item.get("base_sha"))
        ):
            raise ValueError("Ungültiger Verweis auf ein geprüftes Ergebnis.")
        run_id, sha, source_base = item["run_id"], item["sha"], item["base_sha"]
        if run_id in ids or sha in commits:
            raise ValueError("Ein geprüftes Ergebnis wurde mehrfach gewählt.")
        ids.add(run_id)
        commits.append(sha)
        revision = _git(work, "rev-list", "--parents", "-n", "1", sha).stdout.decode().split()
        if revision != [sha, source_base]:
            raise ValueError("Ein geprüftes Ergebnis hat eine abweichende Git-Basis.")
        if _git(work, "merge-base", "--is-ancestor", source_base, base, allow=(1,)).returncode:
            raise ValueError("Die Basis eines geprüften Ergebnisses gehört nicht zur aktuellen Git-Historie.")
        _validate_diff(work, run, allowed, source_base, sha)
    return commits


def _text_conflict(work, tree, path, left, right):
    blob = _git(work, "cat-file", "blob", tree + ":" + path).stdout
    try:
        blob.decode()
    except UnicodeError:
        return False
    if b"\0" in blob:
        return False
    for prefix, revision in ((b"<", left), (b">", right)):
        marker = rb"^" + prefix + rb"{7,} " + revision.encode() + rb"(?::[^\r\n]*)?\r?$"
        if not re.search(marker, blob, re.MULTILINE):
            return False
    return bool(re.search(rb"^={7,}\r?$", blob, re.MULTILINE))


def _merge(work, left, right, run, allowed):
    result = _git(work, "merge-tree", "--write-tree", "--no-messages", "-z", left, right, allow=(1,))
    raw_tree, *entries = _records(result.stdout)
    tree = raw_tree.decode()
    stages = {}
    if result.returncode:
        for entry in entries:
            fields, raw = entry.split(b"\t", 1)
            mode, _, stage = fields.split()
            path = _path(raw)
            _check_path(path, run, allowed)
            if mode not in _FILE_MODES:
                raise ValueError("Nicht automatisch auflösbarer Git-Konflikt: " + path)
            stages.setdefault(path, set()).add(stage)
        if not stages:
            raise ValueError("Git meldet einen Konflikt ohne auflösbare Dateien.")
        for path, present in stages.items():
            if not {b"2", b"3"}.issubset(present) or not _text_conflict(work, tree, path, left, right):
                raise ValueError("Nicht automatisch auflösbarer Git-Konflikt: " + path)
    return tree, sorted(stages)


def prepare(work, run, project):
    """Stage the composition, including ordinary conflict text, without advancing HEAD."""
    allowed = write_policy.allowed_paths(run, project)
    commits = _inputs(work, run, allowed)
    head = _git(work, "rev-parse", "HEAD").stdout.decode().strip()
    if (
        _git(work, "symbolic-ref", "--quiet", "HEAD", allow=(1,)).returncode != 1
        or _git(work, "status", "--porcelain", "--untracked-files=all", "--ignored=matching").stdout
        or _git(work, "merge-base", "--is-ancestor", run["base_sha"], head, allow=(1,)).returncode
        or run.get("sha", head) != head
    ):
        raise ValueError("Die Integration benötigt einen sauberen, losgelösten Checkout des Laufs.")
    current = head
    for revision in commits[:-1]:
        tree, conflicts = _merge(work, current, revision, run, allowed)
        if conflicts:
            raise ValueError(
                "Ein früher Git-Konflikt verhindert die sichere Integration weiterer Ergebnisse: "
                + ", ".join(conflicts)
            )
        # Record ancestry for the next merge without creating any refs or changing the checkout.
        commit = _git(
            work,
            "commit-tree",
            tree,
            "-p",
            current,
            "-p",
            revision,
            "-m",
            "Compose checked results",
            env=_COMPOSITION_IDENTITY,
        )
        current = commit.stdout.decode().strip()
    tree, conflicts = _merge(work, current, commits[-1], run, allowed)
    files = _validate_diff(work, run, allowed, head, tree)
    _git(work, "read-tree", "-m", "-u", head, tree)
    return {"conflicts": conflicts, "files": files}


def _added_marker(work, base, marker, *paths):
    diff = _git(
        work,
        "diff",
        "--no-renames",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--text",
        "--unified=0",
        base,
        "--",
        *paths,
    ).stdout
    return any(line.startswith(b"+") and marker.fullmatch(line[1:]) for line in diff.split(b"\n"))


def validate_resolution(work, run):
    """Reject conflict markers in the proposed project diff and any unmerged entries."""
    head = _git(work, "rev-parse", "HEAD").stdout.decode().strip()
    if run.get("sha", head) != head or _git(work, "ls-files", "--unmerged", "-z").stdout:
        raise ValueError("Die Konfliktauflösung hat einen unerwarteten Git-Stand.")
    allowed = write_policy.allowed_paths(run, {"allowed_paths": []})
    _validate_diff(work, run, allowed, head)
    base = run["base_sha"]
    project_paths = (".", ":(exclude,literal).factory", ":(exclude,literal)" + run["spec_path"])
    conflict_paths = [
        ":(literal)" + path for path in run.get("previous", {}).get("conflicts", []) if isinstance(path, str)
    ]
    # A standalone divider is also a valid Markdown heading in a cleanly merged file.
    if _added_marker(work, base, _MARKER, *project_paths) or (
        conflict_paths and _added_marker(work, base, _DIVIDER, *conflict_paths)
    ):
        raise ValueError("Die Konfliktauflösung enthält weiterhin Git-Konfliktmarkierungen.")
    for raw in _records(_git(work, "ls-files", "--others", "--exclude-standard", "-z").stdout):
        path = _path(raw)
        _check_path(path, run, allowed)
        file = work / path
        if file.is_symlink() or not file.is_file():
            raise ValueError("Nur reguläre Dateien können integriert werden: " + path)
        with file.open("rb") as stream:
            if any(_MARKER.fullmatch(line.removesuffix(b"\n")) for line in stream):
                raise ValueError("Die Konfliktauflösung enthält weiterhin Git-Konfliktmarkierungen: " + path)
