"""The project describes its tests. The Hub links scenarios without knowing the language."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import test_requirement_evaluation as report_tests
from requirement_demo import INTERFACE, run_cli, seed
from windmill_factory import contracts, core, prompts, scenario_tests, verification

factory = report_tests.factory
SPEC = {"files": ["e2e/**/*.spec.ts"], "scenario": "[{id}]", "assertion": "expect("}
# Output of Playwright 1.x with two browser projects. It names neither the folder nor a line.
PLAYWRIGHT = """<testsuites id="" name="" tests="4" failures="0" skipped="2" errors="0" time="1.6">
<testsuite name="search.spec.ts" hostname="desktop" tests="2" failures="0" skipped="1" errors="0">
<testcase name="Search › [SEARCH-EMPTY] shows a clear notice" classname="search.spec.ts" time="0.007"></testcase>
<testcase name="Search › [SEARCH-SKIP] later" classname="search.spec.ts">
<properties><property name="skip" value=""></property></properties><skipped></skipped></testcase>
</testsuite>
<testsuite name="search.spec.ts" hostname="mobile" tests="2" failures="0" skipped="1" errors="0">
<testcase name="Search › [SEARCH-EMPTY] shows a clear notice" classname="search.spec.ts" time="0.002"></testcase>
<testcase name="Search › [SEARCH-SKIP] later" classname="search.spec.ts"><skipped></skipped></testcase>
</testsuite></testsuites>"""
TYPESCRIPT = """import { test, expect } from '@playwright/test';
test.describe('Search', () => {
  test('[SEARCH-EMPTY] shows a clear notice', async ({ page }) => {
    await page.goto('/');

    await expect(page.getByText('No matches')).toBeVisible();
  });
  test.skip('[SEARCH-SKIP] later', async () => {
    expect(1).toBe(1);
  });
});
"""


def repository(folder, files):
    folder.mkdir()
    for name, body in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(body)
    for args in (["init", "-q"], ["add", "."], ["-c", "user.name=T", "-c", "user.email=t@example.invalid",
                                              "commit", "-qm", "Tests"]):
        subprocess.run(["git", "-C", str(folder), *args], check=True)
    return folder, core.git(folder, "rev-parse", "HEAD")


def test_playwright_report_links_to_the_checked_source(tmp_path):
    # GIVEN a real report with two browsers and a skipped test
    report = tmp_path / "junit.xml"
    report.write_text(PLAYWRIGHT)
    status, counts, ids, sources, linked = verification.junit(report, 0, SPEC)
    assert (status, counts, ids, sources) == ("passed", {"tests": 4, "skipped": 2}, ["SEARCH-EMPTY"], [])
    # THEN both browsers count as one test and the skipped one does not count
    assert linked == {"SEARCH-EMPTY": 1}
    repo, revision = repository(tmp_path / "repo", {"e2e/shop/search.spec.ts": TYPESCRIPT, "notes.md": "[SEARCH-EMPTY]"})
    ((path, line, source, assertion),) = scenario_tests.locate(repo, revision, SPEC, "SEARCH-EMPTY", 1)
    assert (path, line, assertion) == ("e2e/shop/search.spec.ts", 3, True)
    assert "No matches" in source and "SEARCH-SKIP" not in source
    # WHEN no description exists THEN names are not interpreted
    assert verification.junit(report, 0)[2:] == ([], [], {})


@pytest.mark.parametrize(("path", "spec", "body", "line"), [
    ("search/search_test.go", {"files": ["**/*_test.go"], "scenario": "[{id}]", "assertion": "t.Error"},
     'func TestSearch(t *testing.T) {\n\tt.Run("[SEARCH-EMPTY] notice", func(t *testing.T) {\n'
     '\t\tif got != want {\n\t\t\tt.Errorf("got %s", got)\n\t\t}\n\t})\n}\n', 2),
    ("spec/search_spec.rb", {"files": ["spec/*_spec.rb"], "scenario": "<{id}>", "assertion": "expect("},
     "describe 'Search' do\n  it '<SEARCH-EMPTY> notice' do\n    expect(page).to have_text('x')\n  end\nend\n", 2),
])
def test_other_languages_need_no_hub_change(tmp_path, path, spec, body, line):
    scenario_tests.validate(spec)
    repo, revision = repository(tmp_path / "repo", {path: body})
    ((found, number, _, assertion),) = scenario_tests.locate(repo, revision, spec, "SEARCH-EMPTY", 1)
    assert (found, number, assertion) == (path, line, True)


def test_ambiguous_or_missing_source_is_not_evidence(tmp_path):
    name = "e2e/search.spec.ts"
    twice = TYPESCRIPT.replace("[SEARCH-SKIP]", "[SEARCH-EMPTY]")
    repo, revision = repository(tmp_path / "repo", {name: twice, "other/x.spec.ts": "test('[OTHER] x')"})
    # One of two places did not run. The Hub cannot tell which.
    assert scenario_tests.locate(repo, revision, SPEC, "SEARCH-EMPTY", 1) is None
    assert len(scenario_tests.locate(repo, revision, SPEC, "SEARCH-EMPTY", 2)) == 2
    # Outside the declared files, a shorter ID, another commit
    for identifier in ("OTHER", "SEARCH", "MISSING"):
        assert scenario_tests.locate(repo, revision, SPEC, identifier, 1) is None
    assert scenario_tests.locate(repo, "0" * 40, SPEC, "SEARCH-EMPTY", 2) is None


def test_assertion_of_the_next_test_does_not_count(tmp_path):
    body = "test('[A] empty', () => {\n});\ntest('[B] real', () => {\n  expect(1).toBe(1);\n});\n"
    repo, revision = repository(tmp_path / "repo", {"e2e/a.spec.ts": body})
    assert scenario_tests.locate(repo, revision, SPEC, "A", 1)[0][3] is False
    assert scenario_tests.locate(repo, revision, SPEC, "B", 1)[0][3] is True


@pytest.mark.parametrize("change", [
    {"files": []}, {"files": ["/etc/*"]}, {"files": ["../x"]}, {"files": [".factory/*"]}, {"files": [":(top)x"]},
    {"files": "e2e"}, {"files": ["a//b"]}, {"scenario": "{id}"}, {"scenario": "[{id}"}, {"scenario": "test_{id}_x"},
    {"scenario": "[{id}{id}]"}, {"scenario": "[id]"}, {"scenario": None}, {"assertion": ""}, {"assertion": "a\nb"},
    {"language": "ts"},
])
def test_invalid_description_is_rejected(change):
    with pytest.raises(ValueError, match="tests"):
        scenario_tests.validate(SPEC | change)


def test_description_needs_a_check_with_a_report():
    head = "version: 1\nactions:\n"
    tests = "tests: " + json.dumps(SPEC)
    valid = contracts.interface(f"{head}  checks.e2e: {{argv: [x], report: a.xml, {tests}}}\n")
    assert valid["actions"]["checks.e2e"]["tests"] == SPEC
    for action in (f"checks.e2e: {{argv: [x], {tests}}}", f"scripts.e2e: {{argv: [x], report: a.xml, {tests}}}"):
        with pytest.raises(ValueError, match="needs a checks"):
            contracts.interface(f"{head}  {action}\n")


def test_agents_learn_the_convention_of_the_checks_in_use():
    harness = {"selected": ["checks.unit"], "actions": {
        "checks.unit": {"argv": ["x"]}, "checks.e2e": {"argv": ["x"], "tests": SPEC},
    }}
    assert scenario_tests.prompt(harness, {"verify": {"checks": ["checks.unit"]}}) == ""
    text = scenario_tests.prompt(harness, {"browser": {"checks": ["checks.e2e"]}})
    assert "checks.e2e, put [ID]" in text and "e2e/**/*.spec.ts" in text
    assert prompts.STAGES["implement"].count(prompts.INTERNAL_MAPPING) == 1


# The seeded project allows only this path. Its content is deliberately not Python.
FOREIGN = "scenario('[SEARCH-MATCH] finds pear', () => {\n  expect(search('Pear')).toEqual(['Pear']);\n});\n"
RUNNER = """
import re, pathlib
names = re.findall(r"'(.*?)', \\(\\)", pathlib.Path('test_search.py').read_text())
cases = ''.join('<testcase name="%s" classname="search"/>' % n for n in names)
pathlib.Path('results.xml').write_text('<testsuite tests="%d">%s</testsuite>' % (len(names), cases))
"""


@pytest.mark.parametrize(("body", "verdict", "kind"), [
    (FOREIGN, "linked", "junit-source"),
    (FOREIGN.replace("expect(", "check("), "open", "junit-marker"),
    ("// [SEARCH-MATCH] copied\n" + FOREIGN, "unknown", "junit-marker"),
])
def test_complete_order_reports_the_declared_test(factory, tmp_path, body, verdict, kind):
    boundary, endpoint = factory
    interface = INTERFACE.replace("[python3, -m, pytest, -v, --junitxml=results.xml]", json.dumps(["python3", "-c", RUNNER]))
    interface += "    tests: " + json.dumps(SPEC | {"files": ["test_*.py"]}) + "\n"
    # WHEN a complete order runs with a runner the Hub does not know
    run = seed(tmp_path, endpoint, test=body, interface=interface)
    report = json.loads(Path(run_cli(endpoint, "fixture-evaluator").stdout.strip()).read_text())
    # THEN only an unambiguous test with the declared assertion is assigned
    match, empty = report["scenarios"]
    assert run["state"] == "completed" and empty["rule"]["verdict"] == "open"
    (proof,) = match["rule"]["evidence"]
    assert (match["rule"]["verdict"], proof["kind"]) == (verdict, kind)
    if verdict == "linked":
        assert (proof["path"], proof["line"], proof["test"]) == ("test_search.py", 1, "[SEARCH-MATCH]")
        assert proof["revision"] == run["delivery"]["sha"] and match["model"]["verdict"] == "supported"
    else:
        assert "path" not in proof


SUBTESTS = """import unittest

class Artwork(unittest.TestCase):
    def test_sources(self):
        for source in range(3):
            with self.subTest(source=source):
                BODY

def test_plain():
    pass
"""


@pytest.mark.parametrize(("body", "expected", "counts"), [
    ("self.assertLess(source, 3)", "passed", {"tests": 2, "skipped": 0}),
    ("if source: self.skipTest('offline')", "passed", {"tests": 2, "skipped": 1}),
    ("self.assertNotEqual(source, 1)", "failed", {"tests": 2, "skipped": 0}),
])
def test_real_pytest_subtests(tmp_path, body, expected, counts):
    # GIVEN pytest counts each subtest but lists only the test that contains them
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "test_artwork.py").write_text(SUBTESTS.replace("BODY", body))
    report = tmp_path / "junit.xml"
    subprocess.run([sys.executable, "-m", "pytest", "-q", "--junitxml=junit.xml"], cwd=tmp_path, capture_output=True)
    assert 'tests="5"' in report.read_text() or expected == "failed"
    # THEN the report is readable, and a failed subtest still fails it
    assert verification.junit(report, 0)[:2] == (expected, counts)


CASE = '<testcase name="one"/>'


@pytest.mark.parametrize(("report", "expected"), [
    # Counters that hide an unlisted failure, error or skipped test.
    (f'<testsuites name="pytest tests"><testsuite tests="3" failures="1" errors="0" skipped="0">{CASE}</testsuite></testsuites>', "failed"),
    (f'<testsuites name="pytest tests"><testsuite tests="3" failures="0" errors="1" skipped="0">{CASE}</testsuite></testsuites>', "failed"),
    (f'<testsuites name="pytest tests"><testsuite tests="3" failures="0" errors="0" skipped="1">{CASE}</testsuite></testsuites>', "invalid"),
    # Fewer declared than listed, no listed test, or no failure counters at all.
    (f'<testsuites name="pytest tests"><testsuite tests="1" failures="0" errors="0" skipped="0">{CASE}{CASE}</testsuite></testsuites>', "invalid"),
    ('<testsuites name="pytest tests"><testsuite tests="3" failures="0" errors="0" skipped="0"/></testsuites>', "invalid"),
    (f'<testsuites name="pytest tests"><testsuite tests="3" skipped="0">{CASE}</testsuite></testsuites>', "invalid"),
    # Other runners list every test they count.
    (f'<testsuites name="jest tests"><testsuite tests="3" failures="0" errors="0" skipped="0">{CASE}</testsuite></testsuites>', "invalid"),
])
def test_inconsistent_reports_stay_rejected(tmp_path, report, expected):
    path = tmp_path / "junit.xml"
    path.write_text(report)
    assert verification.junit(path, 0)[0] == expected
