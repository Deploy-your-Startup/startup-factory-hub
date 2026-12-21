# ADR 0010 · Station inputs and outputs

Accepted on 21 December 2026. Extends [ADR 0004](0004-factory-engine.md)
and [ADR 0007](0007-project-harness.md).

## Context

A builder knows which test covers each approved scenario. A check between the
builder and reviewer produces its own summary, such as “Project checks passed.”
The reviewer still needs the test locations. Searching older steps for the last
mapping risks reviewing tests from a previous revision. The same problem occurs
when a new check failure follows an earlier review finding.

## Decision

Use **one input list and typed outputs** in the startup's `factory.yaml`.
Keep the vocabulary of the [Open Factory Spec, section 5.3](https://github.com/warpdotdev/open-factory-spec/blob/main/SPEC.md#53-blueprint-factoryyaml--blueprint).
The following resolution, typing and validation rules are Hub decisions.

- `inputs` names both resources from the pinned `factory-interface.yaml` and
  values declared as `station.output` by a direct predecessor. Reject unknown
  names, ambiguous names and references that skip a transition. Do not add a
  second input field such as `receives`.
- `outputs` maps each name to a JSON type (`object`, `array`, `string`, `boolean`
  or `integer`). The Hub identifies the producer on the incoming transition.
  An input from another branch is absent. Never search history for a matching
  field or extract a missing value from a free-text summary.
- A script that forwards a value declares the incoming reference and the
  outgoing name with the same type. A failed check sends declared findings
  without forwarding the success payload. Keep raw command output out of
  feedback. Preserve the line's approval, retry and publication rules.

## Example

This excerpt shows the data declarations within four stations. The project
also declares their kinds, checks and transitions in the full line.

```yaml
implement:
  inputs: [rework.findings]
  outputs: {scenario_tests: object}
verify:
  inputs: [implement.scenario_tests]
  outputs: {scenario_tests: object, findings: array}
review:
  inputs: [product.context, verify.scenario_tests]
  outputs: {decisions: array, findings: array}
  validate_outputs: scripts.validate
rework:
  inputs: [review.findings, verify.findings]
  outputs: {findings: array}
```

On the first build there are no rework findings. The builder maps each scenario
ID to a test file and test name. After the checks pass, the reviewer uses that
map to inspect the assertions against the approved plan and checked revision.
Keep the map internal. It helps locate evidence and cannot prove coverage.

## Validation and retries

Register the review validator as a fixed project action in
`factory-interface.yaml`. The project decides which verdicts are required.
The Hub validates the handoff and routes the outcome. A valid list of findings
can turn a model's `pass` into `revise`. A broken validator or malformed
validator response fails the step. Keep these outcomes distinct.

If review requests changes, `rework` forwards the review findings. If the
next check fails, only that check's findings reach the next build. A fresh
build must supply a fresh mapping before review can use it again.

### Repeating verification after a review question

When a reviewer asks a question, the answer can send the same candidate back
to verification. The answer supplies clarification. The original build still
supplies the test mapping. Bind the verification input to the exact successful
producer step in this run and the revision it supplied. On resumption, check
that binding and rerun the checks. Never reuse the previous verdict.

Reject a mismatched producer or changed candidate. Internal evidence commits
alone may leave the application files unchanged. A failed check or a request
for rework ends the binding. For example, after a repair followed by a review
question, the repeated check must use the repaired build's mapping.

Keep the [executable scenarios](../../tests/native/test_station_outputs.py)
in CI. Changes to this contract must preserve these cases or explicitly
supersede this decision and update the tests and workflow examples together.
