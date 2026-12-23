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

## Required scenarios

Added on 23 December 2026. With `require_scenarios: true` the final check station
compares the approved plan with the test reports of its checks. A scenario without an
executed, passing test sends the order to the `failed` route with the missing IDs. The
default stays off.

- The plan names an ID in the heading (`### Scenario: SEARCH-EMPTY — Notice`) or in a
  comment directly below it (`<!-- id: search/results/empty -->`).
- IDs can have up to eight segments separated by `/` and 160 characters.
- A plan without IDs stops the order, because rework cannot change an approved plan.
- The comparison proves that a named test ran. Review still judges what it asserts.

## Limits

- The ID must appear literally in the source. Names built at runtime are not found.
- Languages that only allow letters and digits in test names need a display name on the
  opening line.
- The assertion is a text match. The Hub does not parse the code, so a comment inside the
  test can satisfy it. Review and the optional model still judge the content.
