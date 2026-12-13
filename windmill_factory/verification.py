"""Structured, revision-bound action evidence stored on a station visit."""

import os
import re
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_REPORT_BYTES = 8 * 1024 * 1024
SCENARIO_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
ENVIRONMENT_ERROR = re.compile(r"Permission denied \(os error 13\)|mounted.*noexec|mise.*not found", re.I)


def report_file(workdir, relative):
    root = Path(workdir).resolve()
    path = root / relative
    if not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError("Unsicherer Pfad zum Testbericht.")
    return path


def file_info(path):
    try:
        return path.stat()
    except FileNotFoundError:
        return None


def junit(path, started):
    """Return only the verdict and counts, only explicit scenario IDs, never test names or output."""
    info = file_info(path)
    if info is None:
        return "missing", None, []
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_REPORT_BYTES:
        return "invalid", None, []
    if info.st_mtime_ns < started or info.st_nlink != 1:
        return "stale", None, []
    # Bound the read independently of the size check and reject DTDs/entities.
    with path.open("rb") as stream:
        data = stream.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES or b"<!DOCTYPE" in data.replace(b"\0", b""):
        return "invalid", None, []
    root = ET.fromstring(data)
    if root.tag not in ("testsuite", "testsuites"):
        return "invalid", None, []
    suites = list(root.iter("testsuite"))
    cases = [case for suite in suites for case in suite.findall("testcase")]
    skipped = sum(case.find("skipped") is not None for case in cases)
    if len(cases) != sum(1 for _ in root.iter("testcase")) or int(root.get("skipped", skipped)) != skipped:
        return "invalid", None, []
    for suite in suites:
        if "skipped" in suite.attrib and not suite.findall("testsuite"):
            if int(suite.attrib["skipped"]) != sum(
                case.find("skipped") is not None for case in suite.findall("testcase")
            ):
                return "invalid", None, []
    counts = {"tests": len(cases), "skipped": skipped}
    if any(
        elem.tag in ("failure", "error") or int(elem.get("failures", 0)) or int(elem.get("errors", 0))
        for elem in root.iter()
    ):
        return "failed", counts, []
    if len(cases) == skipped:
        return "no_tests", counts, []
    scenarios = {
        value
        for case in cases
        if case.find("skipped") is None
        for prop in case.findall("./properties/property")
        if prop.get("name") == "factory.scenario" and SCENARIO_ID.fullmatch(value := prop.get("value", ""))
    }
    return "passed", counts, sorted(scenarios)


def matches_revision(workdir, revision):
    def git(*args):
        return subprocess.run(["git", "-C", str(workdir), *args], capture_output=True, check=False, text=True)

    head = git("rev-parse", "HEAD")
    return (
        head.returncode == 0
        and head.stdout.strip() == revision
        and git("diff", "--quiet", "--no-ext-diff", "--ignore-submodules=none", "HEAD", "--").returncode == 0
    )


def run_action(workdir, key, action, shell, revision):
    report = action.get("report")
    record = {
        "action": key,
        "revision": revision,
        "exit_code": None,
        "outcome": "passed",
        "report_status": "not_checked" if report else "not_required",
    }
    if report:
        record["report_path"] = report
    if revision and not matches_revision(workdir, revision):
        return record | {"outcome": "revision_changed"}
    try:
        if report and file_info(report_file(workdir, report)) is not None:
            return record | {"outcome": "report_stale", "report_status": "stale"}
    except (OSError, RuntimeError, ValueError):
        return record | {"outcome": "report_invalid", "report_status": "invalid"}
    try:
        if report:
            # Compare times from the same filesystem, including its timestamp resolution.
            with tempfile.TemporaryFile(dir=workdir) as marker:
                started = os.fstat(marker.fileno()).st_mtime_ns
        result = shell(action["argv"])
    except OSError:
        return record | {"outcome": "command_unavailable"}
    if not result.get("timed_out"):
        record["exit_code"] = result["exit_code"]
    if revision and not matches_revision(workdir, revision):
        return record | {"outcome": "revision_changed"}
    if result.get("timed_out"):
        return record | {"outcome": "timeout"}
    if result["exit_code"]:
        return record | {
            "outcome": "exit_nonzero",
            "environment_error": bool(ENVIRONMENT_ERROR.search(result["output"])),
        }
    if report:
        try:
            status, counts, scenarios = junit(report_file(workdir, report), started)
        except (OSError, RuntimeError, ValueError, ET.ParseError):
            status, counts, scenarios = "invalid", None, []
        record["report_status"] = status
        if status != "passed":
            record["outcome"] = "report_" + status
        if counts is not None:
            record["report"] = counts
        if scenarios:
            record["scenario_ids"] = scenarios
    return record


def valid_counts(report):
    return (
        isinstance(report, dict)
        and type(report.get("tests")) is int
        and type(report.get("skipped")) is int
        and report["tests"] > report["skipped"] >= 0
    )


def require_passing(result, harness, revision, *, legacy=False):
    """Validate the complete set of pinned actions, in order, at the checked commit."""
    checks = result.get("checks", [])
    selected = harness["selected"]
    if (
        result.get("status") != "pass"
        or not any(key.startswith("checks.") for key in selected)
        or [check.get("action") for check in checks] != selected
    ):
        raise ValueError("Für den aktuellen Stand fehlen erfolgreiche Prüfungen.")
    for key, check in zip(selected, checks, strict=True):
        report = harness["actions"][key].get("report")
        if (
            type(check.get("exit_code")) is not int
            or check["exit_code"] != 0
            or (report and not valid_counts(check.get("report")))
            or (
                not (legacy and "outcome" not in check)
                and (
                    check.get("outcome") != "passed"
                    or check.get("revision") != revision
                    or check.get("report_path") != report
                    or check.get("report_status") != ("passed" if report else "not_required")
                )
            )
        ):
            raise ValueError(f"Für den aktuellen Stand fehlt der erfolgreiche Nachweis für {key}.")
    return checks


def historical(check):
    """Reuse the structured fields from earlier visits without legacy command output."""
    return {
        key: check[key]
        for key in (
            "action",
            "revision",
            "exit_code",
            "outcome",
            "report_status",
            "report_path",
            "report",
            "scenario_ids",
        )
        if key in check
    }
