# ADR 0004 · A reusable core for production lines

Decision of 13 December 2026. Extends [ADR 0002](0002-factory-hub.md)
and [ADR 0003](0003-startup-delivery.md). The [standard line](../station-contracts.md)
combines fixed roles with configurable check stations.

## Decision

We develop the engine as a separable part of the Factory Hub. Deploy Your Startup
remains the first product on which we prove it. The goal is an open-source engine that
can later be used on its own. A separate repository, an additional service and a
second interface would be premature today.

- **Deploy Your Startup** is responsible for the portfolio, Sprowi, templates, product
  experiments, choice of delivery and operations. Here we define which approvals,
  checks and reviews a feature needs.
- **The engine** validates the line, enforces these requirements, executes stations and
  records decisions and evidence. Windmill remains the first executor. The core knows
  the kind of a station and its permitted results. A station's name gives it no rights.
- **The designer and factory view** share the resolved line with the execution. The
  preview shows possibilities, the run shows real visits, waiting times and
  transitions. The same drawing also works with a check station of a different name.

The first test is the existing feature line. The second is a small product experiment
with a measurement rule agreed in advance, an observation and a decision by the owner.
We will consider extracting the engine once both lines run on the same core and an
example works without the portfolio and Sprowi.

## What should disappear from the core

Today, [line.py](../../windmill_factory/line.py) determines order and names,
[flow.py](../../windmill_factory/flow.py) builds separate Windmill branches for the
feature line, and [factory-view.js](../../static/factory-view.js) knows, among other
things, the names for approval and rocket building. This makes a second line harder.
We move these assumptions into the respective line template and its rules. Before the
start, the engine checks that no reachable delivery path can bypass mandatory stations.

| Building block | Who decides? | What counts as evidence? |
| --- | --- | --- |
| Agent | The model proposes one of the permitted results. The engine checks it. | Inputs, result and affected revision |
| Script | The worker executes the approved action ID from the project contract. | Action, revision, exit code and, if a report is agreed, its fresh, valid content |
| Human | An authorized person decides on the specific item presented. | Decision on the presented plan and revision |
| Transition | The engine assigns the checked result to a permitted edge and enforces the limits. | Visit, result, chosen edge and remaining attempts |

An action is determined by its implementation. A name such as `verify`, an icon or a
prompt must give an agent neither write permissions nor the authority to create a script
success or an approval. If an action is missing, a result is unknown or rework is
exhausted, the line stops safely. Freely worded conditions can serve as a task for an
agent station. Only checked results count for binding transitions.

## What is preserved at delivery

1. For each attempt, the Hub resolves defaults, explicit opt-outs and
   `factory-interface.yaml`. Line structure, actions, permissions and base commit are
   fixed for this attempt. Model changes for later visits stay visible in the history.
   Existing runs keep their previous revision.
2. If the agent reports success and the process returns exit code 1, the check has
   failed. The same applies to exit code 0 with an agreed JUnit report that has
   failures, no executed tests or is not fresh. The
   [check](../../windmill_factory/worker.py) stays independent of the model. Rework is
   limited.
3. A changed candidate needs new checks and the required independent reviews. Only the
   proven commit may be delivered. Another push attempt uses the same commit.
   Deselected publications stay off, including for repetitions and in the designer.

## Relationship to the Open Factory Spec

As of 16 December 2026. We keep our `factory.yaml` and the project contract
`factory-interface.yaml`, each in version 1. The field `schemaVersion: "0.2.0"` of the
[Open Factory Spec](https://github.com/warpdotdev/open-factory-spec/blob/main/SPEC.md)
would promise a different syntax and execution semantics. We therefore do not emit it.
Existing projects need no OFS migration.

The [blueprints](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/blueprints.md)
offer a good model for stations, transitions and human decisions. A product review can
be described as a gate over a checked delivery. Its answer applies only to the commit
shown. The Hub separates displaying a PR link from the permission to change that PR.
Descriptive stage outputs alone define neither the type of an image pair nor the
lifetime of an interactive preview. These domain requirements belong in the Hub and the
project contract.

### What we adopt from hooks

[OFS 0.2.0](https://github.com/warpdotdev/open-factory-spec/blob/main/SPEC.md#hook-sources-and-enforcement)
orders hook sources and protects Factory requirements from removal by workers. Workers
can explicitly clear their inherited list. As design rules, we adopt the separation of
optional station defaults from binding rules, and checking the source before execution.
A declaration grants no rights. For a future import, order, explicit opt-out and
mandatory requirements must be checked separately.

The hook profile of the respective runtime determines events, payloads, commands and
approvals. A hook alone therefore does not guarantee a passed mandatory check on the
delivery commit. Our fixed actions, exit codes and bound evidence remain authoritative.
An unknown mandatory profile blocks execution. A field such as `x-dys` could describe
the presentation but does not guarantee portable execution.

We therefore separate the input format from the resolved line. A later OFS importer can
produce the same line. Windmill, designer and rendering read from it. Unknown mandatory
functions must produce an understandable error before the start. An export must disclose
losses and, if guarantees are missing, refuse output as an executable line.

**When do we switch?** We will consider switching as soon as the same executable
scenarios produce the same permitted transitions, blocks, evidence and delivery
decisions through both input formats. This includes old approvals, a changed commit and
disabled publication. Until then we maintain one input format. A second runtime or a
public standard of our own would double the checking effort today.

## How the Factory learns

[Scorers](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/scorers.md)
assess completed work against verifiable criteria.
[Benchmarks](https://github.com/warpdotdev/open-factory-spec/blob/main/docs/benchmarks.md)
compare variants on the same tasks. Assessments stay separate from the delivery path.
They can justify a proposed change. The owner decides on adoption after a comparison.
Whether a product helps people is something we measure separately by their behavior.

[Example and division of work](../factory-engine-plan.md)

## Follow-up check of the engine

After the first delivery, there was no connection between additional check stations and
the report. An independent behavior test also showed that even a test that is inadequate
for the domain can name the right scenario. The second evaluation rule therefore
separates the assignment to the source from the domain verdict. It considers only the
last complete sequence of checks and reviews for the revision concerned. A real
repetition remains a separate attempt with predecessor, Git base and entry point. To
assess a rule change, the controlled comparison with an independent behavior test
remains necessary.

The line template supplied in `factory.yaml` contains the order, roles, branches, retry
limits and display of the feature line. A project's configuration may change station IDs.
The Hub assigns the corresponding operations from the trusted template. Renaming gives a
project no new write permissions. Git access, check, approval and handoff remain
executable code. Adding a new kind of operation still requires an implementation in the
Hub. Wiring an existing check or renaming a station requires no change to the executor.


## Project-defined feature lines

A complete project file chooses the entry station, operations and edges. The
historical editor template is only for importing inherited documents. A role
binds a trusted executor and permissions. It never adds a station or a route.
The project may omit planning, approval, validation, review, feedback and
publication. A declared gate must protect the build on every path. Delivering
requires evidence for the exact revision. An unpublished run can finish
without that evidence and cannot be published later.

Windmill OSS 1.910.0 already supplies the branch, loop and suspend primitives.
The Hub validates project capabilities, revision evidence and retry budgets.
Previous attempts continue with the graph and artifact protocol pinned at start.

## Separate station identity from execution

An explicit feature graph preserves the project ID of every visit. Multiple
stations can invoke the same operation. The ID selects instructions, resources,
skills, checks, transitions and evidence. A review of accessibility and a review
of copy can both use `uses: review`. Neither can satisfy the other's evidence
requirement. Execution order comes from the edges, including when a YAML editor
sorts the mapping alphabetically.

The compiler binds `uses` to the worker contracts and retains the original
operation when exporting YAML. Existing `kind` and `role` bindings remain valid.
Multiple `verify` stations check the same candidate. Only the last one writes
the final receipt. Multiple `approval` stations bind answers to individual
visits and revisions. Only `approve_plan` can authorize the run's plan.
Plan creation, plan authorization, the final receipt and publication each
have one owner. An ID, prompt or skill cannot grant permissions.

Windmill OSS 1.910.0 executes the existing loop, branches and suspensions.
The Hub validates project bindings and counts completed returns per edge in the
existing checkpoint transaction. Windmill job retries would repeat the same job
without the project's decision, revision evidence or workflow counter. A local
return limit can only tighten the shared limit. Existing attempts use their
pinned graphs.
