"""Structured, revision-bound action evidence stored on a station visit."""

import hashlib
import os
import re
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from . import scenario_tests

MAX_REPORT_BYTES = 8 * 1024 * 1024
SCENARIO_ID = re.compile(scenario_tests.ID)
ENVIRONMENT_ERROR = re.compile(r"Permission denied \(os error 13\)|mounted.*noexec|mise.*not found", re.I)
MAX_SCENARIO_LOCATIONS = 256
TEST_PATH = re.compile(r"[A-Za-z0-9_.\-/]{1,256}\.py")
TEST_NAME = re.compile(r"test_[A-Za-z0-9_]{1,128}")


def valid_test_path(path):
    return (
        isinstance(path, str)
        and TEST_PATH.fullmatch(path)
        and not PurePosixPath(path).is_absolute()
        and ".." not in PurePosixPath(path).parts
        and not PurePosixPath(path).is_relative_to(".factory")
        and str(PurePosixPath(path)) == path
    )


def source_location(case):
    path = case.get("file")
    line = case.get("line", "")
    name = case.get("name", "").partition("[")[0]
    if valid_test_path(path) and re.fullmatch(r"[0-9]{1,6}", line) and TEST_NAME.fullmatch(name):
        return path, int(line) + 1, hashlib.sha256(name.encode()).hexdigest()
    return None


def report_file(workdir, relative):
    root = Path(workdir).resolve()
    path = root / relative
    if not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError("Unsafe path to the test report.")
    return path


def file_info(path):
    try:
        return path.stat()
    except FileNotFoundError:
        return None


def pytest_subtests(root, suites, cases):
    """Pytest counts every subtest, but lists only the test that contains them.

    Its report never says how many subtests passed, so the surplus stays unexplained. Accept it only
    from pytest and only when every other counter is declared. The caller rejects declared failures.
    """
    if root.tag != "testsuites" or root.get("name") != "pytest tests" or list(root) != suites or len(suites) != 1:
        return False
    stated = [suites[0].get(name, "") for name in ("tests", "failures", "errors", "skipped")]
    if not cases or not all(re.fullmatch(r"[0-9]+", value) for value in stated):
        return False
    # Each skipped subtest adds its own element to the containing test.
    return int(stated[0]) > len(cases) and int(stated[3]) == sum(len(case.findall("skipped")) for case in cases)


def consistent_counts(root, suites, cases, skipped):
    """Some runners omit counters. Check each declared counter against its descendants."""
    if pytest_subtests(root, suites, cases):
        return True
    totals = {}
    containers = suites if root.tag == "testsuite" else [root, *suites]
    for container in reversed(containers):
        children = container.findall("testcase")
        nested = [totals[child] for child in container.findall("testsuite")]
        tests = len(children) + sum(count for count, _ in nested)
        skipped_here = sum(case.find("skipped") is not None for case in children)
        skipped_here += sum(count for _, count in nested)
        for attribute, actual in (("tests", tests), ("skipped", skipped_here)):
            stated = container.get(attribute)
            if stated is not None and (not re.fullmatch(r"[0-9]+", stated) or int(stated) != actual):
                return False
        totals[container] = tests, skipped_here
    return totals[root] == (len(cases), skipped)


def junit(path, started, tests=None):
    """Keep only status, counts, scenario IDs and bounded optional source coordinates."""
    info = file_info(path)
    if info is None:
        return "missing", None, [], [], {}
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_REPORT_BYTES:
        return "invalid", None, [], [], {}
    if info.st_mtime_ns < started or info.st_nlink != 1:
        return "stale", None, [], [], {}
    # Bound the read independently of the size check and reject DTDs/entities.
    with path.open("rb") as stream:
        data = stream.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES or b"<!DOCTYPE" in data.replace(b"\0", b""):
        return "invalid", None, [], [], {}
    root = ET.fromstring(data)
    if root.tag not in ("testsuite", "testsuites"):
        return "invalid", None, [], [], {}
    suites = list(root.iter("testsuite"))
    cases = [case for suite in suites for case in suite.findall("testcase")]
    skipped = sum(case.find("skipped") is not None for case in cases)
    if len(cases) != sum(1 for _ in root.iter("testcase")) or not consistent_counts(root, suites, cases, skipped):
        return "invalid", None, [], [], {}
    counts = {"tests": len(cases), "skipped": skipped}
    if any(
        elem.tag in ("failure", "error") or int(elem.get("failures", 0)) or int(elem.get("errors", 0))
        for elem in root.iter()
    ):
        return "failed", counts, [], [], {}
    if len(cases) == skipped:
        return "no_tests", counts, [], [], {}
    scenarios, locators = set(), set()
    for case in cases:
        if case.find("skipped") is not None:
            continue
        ids = {
            value for prop in case.findall("./properties/property")
            if prop.get("name") == "factory.scenario" and SCENARIO_ID.fullmatch(value := prop.get("value", ""))
        }
        scenarios.update(ids)
        if tests or not ids or locators is None:
            continue
        if position := source_location(case):
            locators.update((identifier, *position) for identifier in ids)
            if len(locators) > MAX_SCENARIO_LOCATIONS:
                locators = None
    sources = [
        {"scenario_id": identifier, "path": path, "line": line, "name_digest": digest}
        for identifier, path, line, digest in sorted(locators or ())
    ]
    linked = scenario_tests.executed(tests, cases) if tests else {}
    return "passed", counts, sorted(scenarios | linked.keys()), sources, linked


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
    if "evidence" in action:
        from . import visual_evidence, visual_review, visual_scenes

        try:
            spec = action["evidence"]
            if "ai" in spec:
                visual_scenes.require_clean(Path(workdir), spec["ai"])
            else:
                visual_evidence.require_clean(Path(workdir), spec)
        except (OSError, ValueError):
            return record | {"outcome": "screenshots_stale"}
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
            status, counts, scenarios, sources, linked = junit(
                report_file(workdir, report), started, action.get("tests")
            )
        except (OSError, RuntimeError, ValueError, ET.ParseError):
            status, counts, scenarios, sources, linked = "invalid", None, [], [], {}
        record["report_status"] = status
        if status != "passed":
            record["outcome"] = "report_" + status
        if counts is not None:
            record["report"] = counts
        if scenarios:
            record["scenario_ids"] = scenarios
        if sources:
            record["scenario_sources"] = sources
        if linked:
            record["scenario_tests"] = linked
    if "evidence" in action and record["outcome"] == "passed":
        try:
            if "ai" in spec:
                record["scenes"], spec = visual_scenes.read(Path(workdir), spec["ai"])
            images = visual_evidence.collect(Path(workdir), spec) if spec else {}
            record["screenshots"] = visual_review.hashes(images)
        except (OSError, ValueError):
            record["outcome"] = "screenshots_invalid"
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
        raise ValueError("Successful checks are missing for the current revision.")
    for key, check in zip(selected, checks, strict=True):
        report = harness["actions"][key].get("report")
        spec = harness["actions"][key].get("evidence")
        if spec:
            images = check.get("screenshots")
            if "ai" in spec:
                from . import visual_scenes

                spec = visual_scenes.resolve(spec["ai"], check.get("scenes"))
            pairs = spec["screenshots"] if spec else []
            paths = {pair[side] for pair in pairs for side in ("before", "after")}
            if (not isinstance(images, dict) or set(images) != paths
                    or not all(isinstance(d, str) and re.fullmatch("[0-9a-f]{64}", d) for d in images.values())):
                raise ValueError(f"Incomplete image evidence for {key}.")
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
            raise ValueError(f"Successful evidence is missing for the current revision for {key}.")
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
            "screenshots",
            "scenes",
        )
        if key in check
    }
