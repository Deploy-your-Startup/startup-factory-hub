# ADR 0013 · The project describes its tests

Accepted on 21 December 2026. Extends [ADR 0007](0007-project-harness.md).

## Context

The requirement report could assign a scenario only to a Python test. File ending, test
name, line numbers and the assertion were pytest rules inside the Hub. Playwright, Vitest
or Go tests stayed open even when they passed. Adding each language to the Hub would move
the same limit further along.

## Decision

A check in `factory-interface.yaml` can describe its tests: `files`, `scenario` and
`assertion`. The Hub treats all three as plain text and knows no language or runner.

- The JUnit report only supplies the names of executed tests. File and line attributes
  differ between runners, so the Hub does not use them.
- The Hub finds the source itself, in the declared files of the checked commit.
- An ambiguous source is never evidence. Skipped tests do not count.
- The description is part of the frozen project contract, so an order cannot change it.
- **Assigned** has the same meaning as before: a passed test names the scenario and
  contains an assertion. It does not claim that the requirement is covered.

Without `tests`, the previous Python rule stays the default. Existing startups and saved
reports do not change.

## Limits

- The ID must appear literally in the source. Names built at runtime are not found.
- Languages that only allow letters and digits in test names need a display name on the
  opening line.
- The assertion is a text match. The Hub does not parse the code, so a comment inside the
  test can satisfy it. Review and the optional model still judge the content.
