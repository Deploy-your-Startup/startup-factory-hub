"""Find a scenario's test through the project's own description, without knowing its language."""

import re
import subprocess
from collections import Counter

FIELDS = {"files", "scenario", "assertion"}
PATTERN = re.compile(r"(?!/)[A-Za-z0-9_.*/-]{1,256}")
# Specifications nest IDs as capability/requirement/scenario.
ID = r"[A-Za-z0-9][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_.-]+){0,7}"
MAX_ID = 160
MAX_FILES = 20
MAX_BYTES = 200_000


def text(value):
    return isinstance(value, str) and value == value.strip() and 1 <= len(value) <= 100 and value.isprintable()


def validate(value):
    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError("tests needs files, scenario and assertion.")
    files = value["files"]
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES or not all(
        isinstance(item, str) and PATTERN.fullmatch(item) and not {"", ".", "..", ".factory"} & set(item.split("/"))
        for item in files
    ):
        raise ValueError("tests.files needs 1 to 20 relative path patterns, for example e2e/**/*.spec.ts.")
    scenario = value["scenario"]
    before, _, after = scenario.partition("{id}") if text(scenario) else ("", "", "")
    # Delimiters on both sides keep SEARCH from matching SEARCH-EMPTY.
    if "{id}" in after or not before or not after or re.search(r"[A-Za-z0-9_./-]", before[-1] + after[0]):
        raise ValueError('tests.scenario needs {id} between two delimiters, for example "[{id}]".')
    if not text(value["assertion"]):
        raise ValueError('tests.assertion needs the text that starts an assertion, for example "expect(".')
    return value


def executed(spec, cases):
    """Count distinct executed tests per scenario ID. Several browsers can run the same test."""
    before, _, after = spec["scenario"].partition("{id}")
    pattern = re.compile(re.escape(before) + f"({ID})" + re.escape(after))
    found = {
        (identifier, case.get("classname"), case.get("name"))
        for case in cases if case.find("skipped") is None
        for identifier in pattern.findall(case.get("name") or "") if len(identifier) <= MAX_ID
    }
    return dict(sorted(Counter(identifier for identifier, _, _ in found).items()))


def git(repo, *args):
    return subprocess.run(
        ["git", "-c", f"safe.directory={repo}", "-C", str(repo), *args],
        capture_output=True, encoding="utf-8", timeout=30,
    )


def block(lines, start):
    """The opening line and everything indented below it. Never read on into the next test."""
    def indent(line):
        expanded = line.expandtabs(4)
        return len(expanded) - len(expanded.lstrip())

    end = start + 1
    while end < len(lines) and (not lines[end].strip() or indent(lines[end]) > indent(lines[start])):
        end += 1
    return "\n".join(lines[start:end]).rstrip()


def locate(repo, revision, spec, identifier, count):
    """Return (path, line, source, has_assertion) per test, or None without an unambiguous source.

    More places than executed tests means that one of them was skipped or never ran.
    """
    marker = spec["scenario"].replace("{id}", identifier)
    try:
        listed = git(repo, "grep", "-I", "-l", "-z", "-F", "-e", marker, revision, "--",
                     *(":(glob)" + pattern for pattern in spec["files"]))
        paths = [item.removeprefix(revision + ":") for item in listed.stdout.split("\0") if item]
        if listed.returncode or not 1 <= len(paths) <= MAX_FILES:
            return None
        found = []
        for path in paths:
            size = git(repo, "cat-file", "-s", f"{revision}:{path}")
            if size.returncode or int(size.stdout) > MAX_BYTES:
                return None
            blob = git(repo, "cat-file", "blob", f"{revision}:{path}")
            if blob.returncode:
                return None
            lines = blob.stdout.split("\n")
            for index, line in enumerate(lines):
                if marker in line:
                    source = block(lines, index)
                    found.append((path, index + 1, source[:2400], spec["assertion"] in source))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return found if 1 <= len(found) <= count else None


def prompt(harness, stations):
    """Tell builders and reviewers the project's own convention for its checks."""
    used = dict.fromkeys([*harness.get("selected", []), *(k for s in stations.values() for k in s.get("checks", []))])
    specs = {key: harness["actions"][key]["tests"] for key in used if "tests" in harness["actions"].get(key, {})}
    return "".join(
        f'\nFor {key}, put {spec["scenario"].replace("{id}", "ID")} with the approved scenario ID in the name of the '
        f'test that covers it, on the line that opens the test, once per test. Test files: {", ".join(spec["files"])}.'
        for key, spec in specs.items()
    )


def require(result, planned, problem=None):
    """Every approved scenario needs an executed, passing test. No agent takes part in this comparison."""
    explicit = [row for row in planned if row["explicit"]]
    if problem or not explicit:
        # Rework cannot change an approved plan.
        result.update(status="failed", error_kind="environment",
                      summary=problem or "The approved plan names no scenario IDs, so their tests cannot be found.")
        return
    proven = {identifier for check in result["checks"] for identifier in check.get("scenario_ids", [])}
    missing = [row for row in explicit if row["id"] not in proven]
    if not missing:
        return
    findings = [{
        "rule": "scenario-test", "file": row["plan"]["path"].rsplit("/", 1)[-1],
        "problem": f"No passing test names the approved scenario {row['id']}.",
        "fix": "Cover the scenario with a test that runs in these checks and carries this exact ID.",
    } for row in missing]
    result.update(status="failed", findings=findings,
                  summary=f"{len(missing)} of {len(explicit)} approved scenarios have no passing test.")
    if "findings" in result.get("outputs", {}):
        result["outputs"] = {"findings": findings}
