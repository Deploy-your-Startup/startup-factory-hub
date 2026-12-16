"""Collect attribution from Cargo sources used by the locked Windmill build."""

import re
import shutil
from itertools import chain
from pathlib import Path

output = Path("/notices")
output.mkdir()
sources = set()
# Cargo 1.100 places dep-info in per-package build directories.
release = Path("target/release")
for dependency in chain(release.glob("deps/*.d"), release.glob("build/*/*/out/*.d")):
    # Cargo writes absolute paths for registry and Git dependencies into dep-info.
    for path in re.findall(r"/usr/local/cargo/(?:registry/src|git/checkouts)/[^/\s]+/[^/\s]+/", dependency.read_text()):
        sources.add(Path(path))

if not sources:
    raise SystemExit("Missing Cargo source paths in compiler dep-info")

for source in sorted(sources):
    if not source.is_dir():
        continue
    for path in source.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if path.name.upper().startswith(("LICENSE", "LICENCE", "NOTICE", "COPYING", "COPYRIGHT")):
            destination = output / source.name / path.relative_to(source)
            destination.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(path, destination)

if not any(output.iterdir()):
    raise SystemExit("No dependency notices collected")
