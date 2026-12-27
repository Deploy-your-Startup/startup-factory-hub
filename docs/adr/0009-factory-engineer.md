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

## When an order stops, improve the line and try again

Added on 25 December 2026. A coding agent that looks after orders for the owner acts on this
without asking again:

1. **Never finish the order by hand.** Do not write its feature code, repair its branch or open its
   pull request. The goal is a line that delivers, not one delivered feature.
2. **Find the cause.** Read the visits with `startup factory runs show <id>` and the evidence in the
   Hub. Separate a Hub defect, a gap in the project's line and a real product defect.
3. **Fix it at the source.** Correct a Hub defect here, with a regression test. Change a weak
   instruction, missing check or missing tool in the startup's `factory.yaml` or
   `factory-interface.yaml`. Move each repeated finding to the earliest station that can catch it.
   If a review keeps sending work back, let the builder meet that standard first
   ([ADR 0016](0016-converging-reviews.md)).
4. **Retry through the Factory** and compare rounds, tokens and stop reason with the last attempt.
   Repeat from step 2 with the new evidence. Do not retry unchanged, except after an outage.
5. **Report** what stopped the order, what changed in the line and what the retry showed.

Ask the owner only for a product decision, the approval of a plan, an exceeded budget, or a
permission the agent does not have. A failed review is none of these. This duty grants no
permissions: approvals, budgets, branch rules and explicit adoption of model proposals stay.

## Conversation review

Added on 23 December 2026. Counts cannot show that an agent asked for something the owner had
already answered. The owner can therefore start a review of the recorded conversation.

- It is a request in the existing Engineer chat, not a new action or service. Proposals keep
  the same limits.
- The rules are fixed in the Hub, so reviews of different runs stay comparable.
- A model can invent evidence. A problem only counts when the Hub finds its quote in the
  recording. The judgment itself stays with the owner.
- It never runs on a timer, because every review costs tokens.

## Current knowledge, cause and memory

Added on 27 December 2026. The Engineer had a fixed prompt. It did not know newer station settings,
proposed instructions for defects of the Hub and started every conversation from zero.

- **Knowledge comes from the installed Hub.** The list of station settings is built from the
  validator. A test fails when a setting has no explanation. The guides and the Python code of the
  installed version are readable, so a claim about the Hub can be checked. The rights to propose stay the same.
- **The cause comes first.** The answer names the line, the Hub, the product, an outage or an unknown
  cause. The Hub looks up every cited run, visit and Hub file. Without a confirmed run the cause counts
  as not established. This confirms that the evidence exists, not that the judgment is right.
- **A Hub defect becomes a report.** The Hub refuses a line change next to it, because an instruction
  cannot repair the Hub. The owner copies the report. Nothing is sent, because Hub issues are public.
- **The line remembers.** For each line the Hub keeps the last 40 findings with cause, change and
  adoption. Trial results are read from the runs. The next conversation gets them as evidence.
  Order texts are not stored. Deleting a chat removes its entries.

Reading open pull requests of the Hub is left out. It needs network access and a GitHub account.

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
