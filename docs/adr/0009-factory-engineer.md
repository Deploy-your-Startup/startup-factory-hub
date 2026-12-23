# ADR 0009 · Factory Engineer learns from completed and stopped feature orders

18 December 2026. Extends [ADR 0004](0004-factory-engine.md) and
[ADR 0007](0007-project-harness.md).

## Context

A feature can pass review after several expensive corrections. The final result
alone cannot tell us where the line missed a requirement or whether a new check
would have caught it earlier. We need to investigate the original evidence
without changing the order that produced it.

## Decision

**Factory Engineer is the entry point for improving a production line after a
feature order completes or stops.** Diagnosis, proposal, trial and adoption are separate
decisions. Opening the report starts no model session and changes no project files.

Windmill runs the report action and orchestrates trials through the existing
line. The Hub interprets the approved plan, test receipts and attempt history.
This mapping belongs in the Hub because a successful Windmill job alone says
nothing about which acceptance scenarios its tests exercised.

1. **Diagnose.** Inspect unresolved scenarios, repeated stops, rework, human
   decisions, waiting and model usage. A test reference establishes a link.
   Read the assertions and negative cases before claiming coverage. Keep missing
   measurements unknown and reported costs separate from estimates.
2. **Propose.** Trace a finding to the earliest station that could have caught
   it. Sending the editable request invokes a model. Limit proposals to station
   instructions, named actions for existing project commands, appended checks
   or enabling a second review. Preserve approvals, permissions and existing
   checks. Validation in a temporary checkout does not execute the commands.
3. **Try the change.** Review the diff and command effects first. A trial uses
   the original task and Git base in a new order with fresh plan approval.
   Worker permissions and model costs still apply. Remote delivery and automatic
   follow-up are disabled.
4. **Adopt explicitly.** Applying the reviewed proposal writes the process files
   to the configured project branch. A stale base requires a new proposal.
   Prior runs retain their original configuration and evidence.

## Conversation review

Added on 23 December 2026. Counts cannot show that an agent asked for something the owner had
already answered. The owner can therefore start a review of the recorded conversation.

- It is a request in the existing Engineer chat, not a new action or service. Proposals keep
  the same limits.
- The rules are fixed in the Hub, so reviews of different runs stay comparable.
- A model can invent evidence. A problem only counts when the Hub finds its quote in the
  recording. The judgment itself stays with the owner.
- It never runs on a timer, because every review costs tokens.

## How to judge an improvement

For example, if review caught a missing permission check, inspect the test that
should have exercised denied access. A useful trial catches that case earlier
while retaining the successful path. Fewer review rounds alone cannot show this.

The ordinary comparison requires a completed predecessor in the same factory,
project and order with matching task, base, approved plan digest, entry point
and evaluable scenario counts. A trial can show its source separately even when
the plans differ. Check the actual scenarios, models and configuration before
drawing conclusions. Use a controlled comparison to attribute a change to one
variable.

See the [Factory Engineer guide](../requirement-evaluation.md#factory-engineer)
for report fields, limitations and verification scenarios.
