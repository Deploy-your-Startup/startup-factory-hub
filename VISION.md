# Factory Hub vision

Start with a problem someone has. Let the owner follow one idea from the
evidence that inspired it to a small shipped experiment and the observation
that determines what to try next.

The ideas workshop is a shared producer. A founder can ask for a new business
or open a startup and research improvements in its context. Both entrances
use the same research workflow, including its runs, budgets and outputs.
A second entry point must never create a second implementation.

Sprowi should be able to explain a proposal, show the sources, identify a
suitable factory and carry the selected version into an editable brief.
The owner decides whether to refine, discard, build or found a new startup.
Show the journey on the campus. A light comes on when research succeeds,
a blueprint arrives when a draft is ready, and construction marks creation
of a factory. A building alone says nothing about deployment. Keep progress,
failures and recovery accessible without animation.

## One project harness, two ways to work

Owners should always have an interactive path in their local checkout,
without running the Hub or Windmill. They can also delegate a task to the
Factory and step in for decisions. Both paths should use the startup's own
versioned skills, scripts, tests, architecture notes and actions. Show which
capabilities the current runtime actually supports.

Change a production line and its project harness independently. Replay the
same task to see whether a new skill, model or review step helps. Preserve
the original run and let the owner choose what to adopt. See [ADR 0007](docs/adr/0007-projekt-harness.md).

## Grow one reusable engine inside the Hub

We want a team to be able to run the open-source engine with its own
production lines, even without a startup portfolio. Two lines exercise
that boundary inside the Hub today. One delivers a checked feature and
one records a product experiment without a repository.
Sprowi, startup management and the owner's success criteria stay with
Deploy Your Startup.

A line gives agents room to make judgments, programs responsibility for
checks and people control over decisions. A team should be able to rename
a station or add a check without rewriting the renderer or the Windmill
workflow generator. The designer, the animated factory and the execution
history must agree about what ran, what failed and who can act next.

We want owners to see why a line missed a requirement and compare a
proposed fix against the same tasks before adopting it. A better score
cannot override a failed check or grant approval.

See [ADR 0004](docs/adr/0004-factory-engine.md) for the architecture,
the Open Factory Spec decision and the conditions for a future migration.

## Reuse the existing tools

- The portfolio owns its idea cards and Git history. Keep research logs,
  model accounts and private feedback outside delivery commits.
- The Hub owns navigation, typed handoffs, approvals and run receipts.
  Windmill and the existing Sprowi worker execute the work. Share each
  contract across the designer, schedules, manual starts and retries.
- The Startup CLI owns templates, registration, domains, infrastructure,
  credentials and deployment. Use its guided bootstrap and resumable steps.
  Never reproduce those wizards or grant spending authority through a card.
- The development line already handles plan approval, implementation,
  verification and publication. Reuse it for accepted proposals.

## Continue here

The current flow and its limits are in [Sprowi](docs/sprowi.md).
Next, make a reviewed Git revision a selectable publication boundary,
allow other typed output consumers, preserve drafts across CLI onboarding,
and connect measured outcomes to subsequent research. Keep the existing
portfolio review route available until its users can migrate safely.
