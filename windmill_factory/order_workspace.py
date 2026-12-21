"""Bounded file exchange. This module also runs standalone inside the untrusted pod."""

import base64
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import tempfile
import time

MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 4096
MAX_MESSAGE = 16 * 1024 * 1024


def snapshot(root):
    files = {}
    remaining = MAX_BYTES
    for parent, directories, names in os.walk(root, onerror=raise_error):
        # A linked verification worktree has a .git pointer file instead of a directory.
        if parent == str(root):
            for entries in (directories, names):
                if ".git" in entries:
                    entries.remove(".git")
        for name in directories + names:
            path = Path(parent) / name
            mode = path.lstat().st_mode
            if name.casefold() == ".git" or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError("Unsupported workspace entry.")
            if stat.S_ISDIR(mode):
                continue
            if len(files) >= MAX_FILES or path.stat().st_size > remaining:
                raise ValueError("Workspace limit exceeded.")
            with path.open("rb") as stream:
                data = stream.read(remaining + 1)
            remaining -= len(data)
            if remaining < 0:
                raise ValueError("Workspace limit exceeded.")
            files[str(path.relative_to(root))] = [bool(mode & 0o111), base64.b64encode(data).decode()]
    return files


def raise_error(error):
    raise error


def restore(root, files):
    if not isinstance(files, dict) or len(files) > MAX_FILES:
        raise ValueError("Invalid snapshot.")
    remaining = MAX_BYTES
    for name, (executable, encoded) in files.items():
        path = Path(name)
        if (
            not path.parts
            or path.is_absolute()
            or str(path) != name
            or type(executable) is not bool
            or any(part.casefold() in {"..", ".git"} for part in path.parts)
        ):
            raise ValueError("Unsafe workspace path.")
        data = base64.b64decode(encoded, validate=True)
        remaining -= len(data)
        if remaining < 0:
            raise ValueError("Workspace limit exceeded.")
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(data)
        target.chmod(0o755 if executable else 0o644)


def execute(request):
    with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as output:
        root = Path(tmp)
        restore(root, request["files"])
        command = request["command"]
        argv = ["/bin/sh", "-c", command] if isinstance(command, str) else command
        seconds = request["deadline"] - time.time()
        if seconds <= 0:
            return dict(exit_code=124, output="Runner timeout.", timed_out=True)
        try:
            proc = subprocess.Popen(
                argv,
                cwd=root,
                env={"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8"},
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except FileNotFoundError:
            return dict(missing=True)
        try:
            proc.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            return dict(exit_code=124, output="Runner timeout.", timed_out=True)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
        size = output.seek(0, os.SEEK_END)
        output.seek(max(0, size - 24000))
        return dict(
            exit_code=proc.returncode, output=output.read().decode(errors="replace"), files=snapshot(root)
        )


if __name__ == "__main__":
    json.dump(execute(json.load(sys.stdin)), sys.stdout)
