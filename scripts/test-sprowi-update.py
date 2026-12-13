"""Cross-repository E2E. Pass a Factory template checkout with the v0.1.42 history."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

hub = Path(__file__).resolve().parents[1]
template = Path(sys.argv[1]).resolve()
os.environ.update(
    GIT_CONFIG_GLOBAL=os.devnull,
    GIT_CONFIG_NOSYSTEM="1",
    GIT_AUTHOR_NAME="Fixture",
    GIT_AUTHOR_EMAIL="test@example.invalid",
    GIT_COMMITTER_NAME="Fixture",
    GIT_COMMITTER_EMAIL="test@example.invalid",
)


def run(directory, *args, ok=True):
    result = subprocess.run(args, cwd=directory, text=True, capture_output=True)
    if (result.returncode == 0) != ok:
        raise AssertionError(f"{args}: {result.stderr[-1800:]} {result.stdout[-300:]}")
    return result.stdout


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    source, factory = root / "source", root / "owner"
    run(root, "git", "clone", "-q", "--no-local", template, source)
    run(source, "git", "tag", "v9.0.0")
    # GIVEN a real previous release, custom settings and ignored history
    run(
        root,
        "startup",
        "factory",
        "init",
        "--template",
        source,
        "--version",
        "v0.1.42",
        "--project-dir",
        factory,
    )
    run(factory, "git", "init", "-q")
    old = factory / "sprowi"
    records = {
        "projects/startup-factory.json": '{"limits":{"maxRounds":1}}',
        "discovery/config.json": '{"language":"Deutsch"}',
        "tasks/demo/001-test/task.md": "custom brief",
        "runs/demo/result.json": "{}",
        "experiments/test/observation.json": "{}",
        "discovery/state/history/private.txt": "private",
    }
    for path, content in records.items():
        (old / path).parent.mkdir(parents=True, exist_ok=True)
        (old / path).write_text(content)
    run(factory, "git", "add", "-A")
    run(factory, "git", "commit", "-qm", "owner")
    migrate = (sys.executable, hub / "scripts/migrate-sprowi.py", factory)
    target = factory / ".factory-hub/sprowi"
    run(factory, *migrate)
    assert not target.exists()
    (old / "outside").symlink_to(root)
    run(factory, *migrate, "--apply", ok=False)
    (old / "outside").unlink()
    # WHEN importing twice and previewing the upgrade
    for _ in range(2):
        run(factory, *migrate, "--apply")
    update = ("startup", "template", "update", "--version", "v9.0.0")
    assert not run(factory, "git", "status", "--porcelain")
    run(factory, *update, "--dry-run")
    assert (old / "cli.mjs").exists() and not run(factory, "git", "status", "--porcelain")
    run(factory, *update)
    # THEN only Hub code is executable and all owner data remains private
    assert not (old / "cli.mjs").exists() and not (factory / "scripts/sprowi.sh").exists()
    assert not run(factory, "git", "ls-files", "-u")
    for _ in range(2):
        run(factory, *migrate, "--finalize")
    assert not old.exists()
    for path, content in records.items():
        assert (target / path).read_text() == content
        assert (target / "legacy" / path).read_text() == content
    run(factory, "git", "add", "-A")
    assert not run(factory, "git", "ls-files", ".factory-hub")
    run(factory, hub / "scripts/sprowi.sh", "discover", "status")
    print("Owner migration, preview, update and Hub status passed.")
