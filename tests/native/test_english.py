"""ADR 0008: text shipped by the Hub is English."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".html", ".md", ".yaml", ".yml", ".json", ".sh", ".css"}
SKIPPED = ("static/vendor/", "package-lock.json", "tests/native/test_english.py")
GERMAN = re.compile(
    r"[äöüßÄÖÜ]|\b(?:und|oder|nicht|eine[rnms]?|wird|werden|wurde|kein|keine|für|mit|auf|"
    r"noch|sind|dieser?|dieses|diesen|bitte|Auftrag|Fabrik|Freigabe|Prüfung|Umsetzung|"
    r"Nacharbeit|Befund|Stand|Basis|Linie|Lauf)\b"
)


# Sprowi still understands the earlier German commands.
COMMAND_ALIASES = {"static/sprowi-desk.js": re.compile(r"\.test\(value\)|text\.match\(")}
# Non-ASCII bytes are the subject of this test.
EXEMPT = {"tests/native/test_worker.py"}


def findings(paths):
    for path in paths:
        alias = COMMAND_ALIASES.get(path)
        for number, line in enumerate((ROOT / path).read_text().splitlines(), 1):
            match = GERMAN.search(line)
            if match and not (alias and alias.search(line)):
                yield f"{path}:{number}: {match.group()}: {line.strip()[:160]}"


def shipped():
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    return [
        path for path in listed
        if Path(path).suffix in SUFFIXES and path not in EXEMPT
        and not path.startswith(SKIPPED) and (ROOT / path).is_file()
    ]


def test_shipped_text_is_english():
    assert list(findings(shipped())) == []


def test_scan_reports_german(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    (tmp_path / "page.html").write_text("<p>Approval</p>\n<p>Plan nicht freigegeben</p>\n")
    assert [item.split(":")[1] for item in findings(["page.html"])] == ["2"]
