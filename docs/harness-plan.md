# Try out and compare the project harness

For [ADR 0007](adr/0007-project-harness.md). The goal is a repeatable trial at one station. The
owner can test a variant, check its effect and discard it without changing the active process.

## 1. Record the starting point

- Run the existing [review comparison](review-comparison.md) as a control case. Show errors, weak
  tests, false positives and model aborts separately.
- Record the resolved line and the project harness separately. Show the task, start commit, model
  version, evaluation rule and budget on the trial. A changed reference file must change the
  package hash.
- Include a second project with a different test command and a renamed station. The engine must not
  assume any project, skill or model names.

## 2. Use one package in two ways

- A project adds a skill package, improves a script, adds tests and architecture context and
  registers another action. All five changes stay individually verifiable. The line stays unchanged
  as long as only the implementation of an existing ID changes.
- First test a read-only planning station. Call the same package explicitly on the local machine and
  request it through the factory. Compare the package hash, permitted action, question and answer.
  Check that a missing adapter, a missing file and a blocked call are visible errors.
- Existing text skills keep their previous meaning. Define a compatible format for the new package
  references only after the adapter test.

## 3. Windmill pilot before choosing the runtime

Run the [search tour](../demos/engine-search/README.md) in an isolated workspace. Record the build,
edition, job tags and permissions with the account actually used. A successful admin test is not
enough.

| Trial | Acceptance |
| --- | --- |
| Native agent with script tool | A read-only action runs on the intended worker and returns a limited result. |
| Filtered HTTP MCP | The permitted action works. The blocked action is also refused when called directly. No shell escape. |
| Budget pause and resume | Same package and same inputs. A confirmed action is not executed or billed a second time. |
| Parallel checks and technical retry | Independent evidence stays assigned to the same commit. A domain failure triggers no technical retry. |

For each trial, document support, restriction or missing function. Until acceptance succeeds, the
existing executor remains responsible.

## 4. Test variants in the designer

Create a variant from the station visit, show the difference and run it in separate checkouts without
publication. Test the three comparisons from ADR 0007 individually. Alternate the order A/B and B/A.
Include faulty tasks and tasks that are already correct. A higher score with a failed behavior test
must never lead to automatic adoption.

## 5. Compare token usage with quality

Measure the previous text transfer against a short description with selective loading. Check one unused
and one activated skill in each case. Include all model rounds, tool output, cache shares and resumptions.
Show local token counts separately as an estimate. If usage data is missing, total usage stays unknown.
Claim a saving only with equal task quality and complete evidence. Small mandatory instructions may be
loaded directly if an additional round would cost more.
