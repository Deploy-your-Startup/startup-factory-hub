"""Private, content-addressed SKILL.md snapshots. No host paths in the API."""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

PREFIX = "skills.codex."
KEY = re.compile(r"skills\.codex\.[A-Za-z0-9_-]{1,80}\.[a-f0-9]{64}")
LIMIT = 48000


def write(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def sync(data, roots):
    folder = data / "local-skills"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    items = {}
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", entry.name):
                continue
            # Codex installations may link a skill directory into the user catalog.
            # Only open its fixed, regular SKILL.md, never a linked file or sibling.
            try:
                source = entry / "SKILL.md"
                if source.is_symlink() or not source.is_file() or source.stat().st_size > LIMIT * 4:
                    continue
                body = source.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            if not body.strip() or len(body) > LIMIT or "\0" in body:
                continue
            key = PREFIX + entry.name + "." + hashlib.sha256(body.encode()).hexdigest()
            write(folder / key, body)
            items.setdefault(key, {"id": key, "name": entry.name, "size": len(body),
                                   "source": root.parent.name})
    write(folder / "catalog.json", json.dumps(list(items.values())))
    return len(items)


def catalog(data):
    path = data / "local-skills/catalog.json"
    return json.loads(path.read_text()) if path.exists() else []


def read(data, key):
    if not KEY.fullmatch(key):
        raise ValueError("Ungültige lokale Skill-ID.")
    path = data / "local-skills" / key
    if not path.is_symlink() and path.is_file():
        body = path.read_text(encoding="utf-8")
        if hashlib.sha256(body.encode()).hexdigest() == key.split(".")[-1]:
            return body
    raise ValueError("Lokaler Skill fehlt oder wurde verändert. Bitte erneut auswählen.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / ".local/compose")
    home = Path.home()
    count = sync(parser.parse_args().data, [Path(os.getenv("CODEX_HOME") or home / ".codex") / "skills",
                                           home / ".agents/skills"])
    print(f"{count} lokale Codex-Skills im privaten Hub-Katalog.")
