# ADR 0011 · Several lines per startup

Accepted on 21 December 2026. Extends [ADR 0003](0003-startup-delivery.md),
[ADR 0004](0004-factory-engine.md) and [ADR 0006](0006-process-files-in-git.md).

## Context

A startup could declare exactly one startable workflow, and it had to be called
`feature`. A small correction therefore took the same route as a new feature, or
the startup had to weaken the feature line. The name was a Hub decision that
belongs in the startup's `factory.yaml`.

## Decision

Every complete workflow under `workflows` is a **line** that accepts orders. The
startup chooses the names. `label` sets the name shown in the Hub.

- A workflow that another workflow calls with `uses: workflow` is a **delivery
  workflow**. It handles a finished result and does not accept orders. Several
  lines may share one. A line sees only the delivery workflows it reaches.
- `integration`, `experiment` and `discovery` keep their existing meaning. Only
  the `feature` line can hand over to `integration`. Another line routes a
  conflict to `stop`. An unattended pairing also starts from `feature` only. An
  owner or a feature conflict may select a checked result of any line.
- `feature` stays the default when it exists. Files with one line resolve to the
  same graph as before. A startup with several lines and no `feature` has no
  default. The order must name its line.
- An order pins the line together with its graph. A retry, a reviewed proposal
  and the Factory Engineer stay on that line. If the line no longer exists, the
  retry stops with an error. The Hub never falls back to another line.
- The designer, the factory chat and the editor change one line at a time. A
  change that would break another line is rejected. Adding, renaming or removing
  a line is an edit of `factory.yaml` in Git.
- One invalid line shows its error. The other lines keep working.

## Limits

Schedules and external channels do not choose a line yet. They use `feature`, or
the only line. With several lines and no `feature`, their start is rejected with
the list of available lines. Lines share the project's interface, write
permissions and secrets. A line grants no additional access.

## Consequences

The graph carries `workflow_id` for every line except `feature`. Older orders
have no such field and count as `feature`. Recurring findings and run history
are grouped by line, because their stations and limits differ.
