# ADR 0016 · Builders clear the review first and reviews converge

Accepted on 25 December 2026. Extends [ADR 0004](0004-factory-engine.md),
[ADR 0009](0009-factory-engineer.md) and [ADR 0014](0014-native-agent-sessions.md).

## Context

Orders whose checks were all green still stopped at the rework limit. In one order the reviewer
sent the build back four times with new points each time. A later visit rejected a solution an
earlier visit had asked for. Four causes came from the Hub:

- The builder never saw the reviewer's instructions. It learned the standard one finding at a time.
- The reviewer had no memory. Every visit started a new checklist.
- Notes about passed checks were counted and forwarded as defects next to real findings.
- Each round repeats a build, all checks and a review, so a late finding is the most expensive one.

## Decision

1. **The builder reviews first.** `context.upcoming_reviews` gives the last builder before the
   checks the instructions and project documents of each reviewer. It reviews its complete diff
   before handoff and fixes what it finds. The independent review stays and decides.
2. **The reviewer remembers.** `context.earlier_reviews` holds the findings this station already
   sent back on this build, with the reviewed revision. It includes a resumed attempt. A later
   visit first closes these findings. Something new blocks only if it breaks an approved scenario,
   violates a mandatory project rule, loses or exposes data, or came in with a correction.
   A second reviewer never sees the first reviewer's findings.
3. **Only defects go back.** Plain text notes stay with the review. They are forwarded only if
   the reviewer gave no concrete finding at all.

This is a deliberate read of the station's own earlier visits. It does not change the rule in
[ADR 0010](0010-station-inputs-and-outputs.md) that declared values never come from history.

## Limits

- These are instructions to a model. A reviewer can still block without need. The rework limit
  stays as a safety net. A stop there is a case for the [Factory Engineer](0009-factory-engineer.md).
- Self-review costs tokens in every build. Compare rework rounds and total tokens per order
  before and after the change. Fewer rounds alone do not prove better code.

## First real order

Kartenalbum order `ed2572b0d363`, 25 December 2026, one order and no comparison group:

- The first review found four different defects in six entries, the second found none.
- The builder did review itself. It read the decision records again and tested the upgrade of an
  existing profile, but only by hand. The reviewer rightly asked for that test. Builders are now
  told to turn such proof into a project test and to name every test of a scenario.
- 35 of 113 shell calls in both builds read the end of a log. Every call sends the whole session,
  so 97 percent of the builders' tokens were cached input. Builders are now told to wait instead.
