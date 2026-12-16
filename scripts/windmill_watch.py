"""Check the source pin independently of Docker image updates. Dry run by default."""

import json
import operator
import os
import re
import subprocess
import sys
from pathlib import Path

UPSTREAM = "windmill-labs/windmill"
URL = f"https://github.com/{UPSTREAM}"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge, "=": operator.eq}


def api(path, payload=None):
    command = ["gh", "api", path]
    if payload is not None:
        command.extend(["--input", "-"])
    return json.loads(
        subprocess.check_output(command, input=json.dumps(payload).encode() if payload else None)
    )


def pages(path, query=""):
    page = 1
    while True:
        rows = api(f"{path}?{query}per_page=100&page={page}")
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def version(tag):
    if not re.fullmatch(f"v{VERSION}", tag):
        raise ValueError(f"Unexpected Windmill tag: {tag!r}")
    return tuple(map(int, tag[1:].split(".")))


def pinned():
    dockerfile = Path("Windmill.Dockerfile").read_text()
    (tag,) = re.findall(rf"^ADD .*{re.escape(URL)}\.git#(v{VERSION})\s+/src$", dockerfile, re.MULTILINE)
    return tag


def affected(current, expression):
    # Unknown advisory syntax needs manual review. Never silently discard it.
    for term in (expression or "").split(","):
        match = re.fullmatch(rf"(<=?|>=?|=)\s*v?({VERSION})", term.strip())
        if not match:
            return True
        if not OPS[match[1]](version(current), version("v" + match[2])):
            return False
    return True


def notices(current, latest, advisories):
    for advisory in advisories:
        if advisory.get("withdrawn_at"):
            continue
        entries = advisory.get("vulnerabilities") or [{}]
        if any(affected(current, item.get("vulnerable_version_range")) for item in entries):
            key = advisory["ghsa_id"]
            yield (
                key,
                f"[Security] Windmill {key} ({advisory['severity']})",
                (
                    f"Check Windmill {current} against the [security advisory]({URL}/security/advisories/{key}). "
                    "Confirm the affected edition and prioritize remediation before routine updates."
                ),
            )
    if version(latest) > version(current):
        yield (
            latest,
            f"Windmill {latest} available",
            (
                f"Hub pin: {current} → {latest}. [Release notes]({URL}/releases/tag/{latest}) · "
                f"[Compare changes]({URL}/compare/{current}...{latest})\n\n"
                "Review intermediate releases, update the source checksum and version pins together, "
                "then verify migrations, permissions and both worker pools on both architectures."
            ),
        )


def main(publish):
    current = pinned()
    latest = api(f"repos/{UPSTREAM}/releases/latest")["tag_name"]
    print(f"Windmill pin {current}, latest stable {latest}")
    pending = list(notices(current, latest, pages(f"repos/{UPSTREAM}/security-advisories")))
    print(f"{len(pending)} notices for review")
    if not pending or not publish:
        for _, title, _ in pending:
            print(title)
        return
    endpoint = f"repos/{os.environ['GITHUB_REPOSITORY']}/issues"
    existing = {
        issue["body"].splitlines()[0]
        for issue in pages(endpoint, "state=all&")
        if issue.get("body")
        and issue["user"]["login"] == "github-actions[bot]"
        and "pull_request" not in issue
    }
    for key, title, body in pending:
        marker = f"<!-- windmill-watch:{key} -->"
        if marker not in existing:
            print(api(endpoint, {"title": title, "body": f"{marker}\n{body}"})["html_url"])
            existing.add(marker)


if __name__ == "__main__":
    main(sys.argv[1:] == ["--publish"])
