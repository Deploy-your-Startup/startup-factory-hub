# Check evidence on the station visit

The mandatory check saves its evidence in `step.result.checks`. Every entry names the action ID in
`action`, the full Git hash checked in `revision`, the result in `outcome` and the actual process code in
`exit_code`. If there is no process code, the value is `null`. `report_status` describes the evaluation of
the agreed JUnit report. `report_path` is the relative contract path; `report` contains, where readable, the
number of test cases and of skipped cases. Command arguments, console output, test names and XML texts are
not stored here. When a check fails, the Hub saves the last 24,000 characters it printed with the visit and
hides the credentials it knows. The owner reads them under **Job output**. Other agents never receive them,
see [ADR 0010](adr/0010-station-inputs-and-outputs.md). Declared numbers of all tests and of skipped tests must match the test cases contained,
including in nested suites. Pytest counts each subtest but lists only the test that contains it. The Hub
accepts this surplus from a pytest report that declares its failures, errors and skipped tests. `report`
then counts the listed tests. The report does not show which subtests passed. For JUnit test cases with valid Python source coordinates, `scenario_sources` can
additionally contain the relative Git path, the source line and a digest of the test name. The scorer checks
them against the Git commit actually checked before linking them.

For the scorer, a project can explicitly store an approved scenario ID on a JUnit test case:

```xml
<testcase name="empty search">
  <properties>
    <property name="factory.scenario" value="SEARCH-EMPTY"/>
  </properties>
</testcase>
```

The worker takes over this reference as `scenario_ids` on the action entry if the report passed and the test
case was executed. IDs consist of at most 64 ASCII letters, digits, dots, underscores or hyphens and begin with
a letter or digit. For each action, the IDs stay unique and sorted. The scorer can refer to the visit ID, action
ID, commit and scenario ID and compare the reference with the approved plan. The reference alone does not yet
assess how meaningful a test is for the domain. A scorer cannot approve a handoff.

### Describe the project's own tests

Test runners differ in file names, source positions and test names. A startup can
describe its tests on the check in `factory-interface.yaml`. The Hub then needs no
knowledge of the language or the runner.

```yaml
version: 1
actions:
  checks.e2e:
    argv: [npm, run, test:e2e]
    report: reports/junit.xml
    tests:
      files: ["e2e/**/*.spec.ts"]
      scenario: "[{id}]"
      assertion: "expect("
```

- `files`: 1 to 20 path patterns, relative to the repository. `**` matches folders.
- `scenario`: how a test name contains the scenario ID. `{id}` needs a delimiter on
  both sides. Here `test('[SEARCH-EMPTY] shows a clear notice', …)` covers `SEARCH-EMPTY`.
- `assertion`: the text that starts an assertion in these tests.

All three fields are required, and the check needs a JUnit `report`. The worker reads the
IDs from the names of the executed tests and stores the number of distinct tests per ID
as `scenario_tests`. Several browsers that run the same test count once. The scorer then
searches the declared files in the checked commit for the same text:

- The text must be on the line that opens the test. Everything indented below belongs to it.
- Use it once per test. If it appears in more places than tests were executed, for example
  in a comment or a skipped test, the verdict is **unknown**.
- Without the assertion text inside the test, the scenario stays **open**.

Builders and reviewers receive this convention in their instructions. Without `tests`, the
rule for Python source coordinates above applies. See [ADR 0013](adr/0013-project-test-links.md).

Set `require_scenarios: true` on the final check station to make this link mandatory. The
station then fails with the missing IDs if an approved scenario has no executed, passing
test.

The revision of a delivery candidate differs from the internal commit of the station visit. The handoff requires
the complete list of successful actions for the delivery commit and the current history of checks and reviews. An
earlier attempt stays visible as its own run.

## Reproduce locally

```sh
PYTHONPATH=. .venv/bin/python tests/native/test_verification_evidence.py
node tests/verification-browser.cjs
```

The first command creates temporary Git projects and test data from real worker visits under `.local/demo/`. The
second opens these visits in the Hub interface and saves browser views. Both commands use local test doubles for
the model and Windmill, without a shared Windmill workspace or an external publication.

To open a saved visit interactively, for example one with a JUnit failure, use
`node tests/verification-browser.cjs --show failed`. `--show retry` opens the successful repetition.
