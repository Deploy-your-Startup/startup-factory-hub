"""Import local portfolio data before updating the Factory template. Never run imported code."""

import argparse
import hashlib
import os
import shutil
import stat
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ("config.default.json", "projects/startup-factory.json", "discovery/config.json")


def files(folder):
    if folder.is_symlink():
        raise ValueError(f"Symlink refused: {folder}")
    if not folder.exists():
        return
    if not folder.is_dir():
        raise ValueError(f"Expected directory: {folder}")
    for path in folder.rglob("*"):
        mode = path.lstat().st_mode
        if stat.S_ISREG(mode):
            yield path.relative_to(folder)
        elif not stat.S_ISDIR(mode):
            raise ValueError(f"Unexpected file type: {path}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def migrate(factory, apply, finalize=False):
    factory = factory.resolve(strict=True)
    if not (factory / "projects.yaml").is_file() or not (factory / ".startup-factory.yml").is_file():
        raise ValueError("Select the Factory workspace containing projects.yaml and .startup-factory.yml.")
    old = factory / "sprowi"
    private = factory / ".factory-hub"
    target = private / "sprowi"
    if private.is_symlink() or target.is_symlink():
        raise ValueError("Unsafe destination")
    label = "com.startup-factory.discovery." + hashlib.sha256(str(factory).encode()).hexdigest()[:12]
    agent = Path.home() / "Library/LaunchAgents" / (label + ".plist")
    if agent.exists() and (old / "cli.mjs").exists():
        raise ValueError(f"Disable and archive the previous launchd schedule first: {agent}")
    for lock in ("run.lock", "filing.lock"):
        if (old / "discovery/state" / lock).exists():
            raise ValueError("Discovery busy or interrupted. Inspect its lock before continuing.")
    entries = sorted(files(old))
    if target.exists():
        list(files(target))
        if any(
            not (target / "legacy" / name).is_file() or digest(old / name) != digest(target / "legacy" / name)
            for name in entries
        ):
            raise ValueError("Source changed since import. Reconcile manually. No files replaced.")
        if not all((target / name).is_file() for name in SEEDS):
            raise ValueError("Incomplete import. Inspect private storage.")
        if finalize and old.exists():
            if (old / "cli.mjs").exists() or (factory / "scripts/sprowi.sh").exists():
                raise ValueError("Update the template before retiring the legacy directory.")
            destination = target / "retired"
            if destination.exists():
                raise ValueError("Retired directory already exists. Review the remaining files.")
            old.rename(destination)
            print("Preserved remaining files in the private retired directory.")
        print("Already imported. Current settings preserved.")
        return
    if finalize:
        raise ValueError("Import required before finalization.")
    print(f"{len(entries)} legacy files to preserve privately at {target}")
    if not apply:
        return
    private.mkdir(mode=0o700, exist_ok=True)
    ignore = private / ".gitignore"
    if not ignore.exists():
        with ignore.open("x") as stream:
            stream.write("*\n")
    if ignore.is_symlink() or ignore.read_text().strip() != "*":
        raise ValueError("Protect the private directory before migration.")
    with tempfile.TemporaryDirectory(dir=private) as temporary:
        stage = Path(temporary) / "sprowi"
        for name in entries:
            archive = stage / "legacy" / name
            archive.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(old / name, archive)
            if (
                name.parts[0] in {"projects", "experiments", "tasks", "runs"}
                or name.parts[:2] == ("discovery", "state")
                or str(name) in SEEDS
            ):
                active = stage / name
                active.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(archive, active)
        for name in SEEDS:
            if not (stage / name).exists():
                (stage / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / "sprowi" / name, stage / name)
        if sorted(files(old)) != entries or any(
            digest(old / name) != digest(stage / "legacy" / name) for name in entries
        ):
            raise ValueError("Legacy data changed during import. Retry after stopping all writers.")
        stage.rename(target)
    print("Verified import. Keep your backup until after the update. No schedules enabled.")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factory", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--finalize", action="store_true")
    args = parser.parse_args()
    try:
        migrate(args.factory, args.apply, args.finalize)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
