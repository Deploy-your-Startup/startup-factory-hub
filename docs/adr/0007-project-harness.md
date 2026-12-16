# ADR 0007 · One project harness for factory and interactive work

15 December 2026 · Architecture decision for the expansion. Extends
[ADR 0004](0004-factory-engine.md) and [ADR 0006](0006-process-files-in-git.md).
[Implementation plan and acceptance](../harness-plan.md)

## Why two separate changes matter

Did the review miss the error because the station received too little context, or
because the test in the project checks nothing? We want to change each on its own,
try it on the same task and undo it separately.

## One startup, two ways of working

- **Interactive**: the owner works locally with an agent such as Codex or Claude
  Code. They can choose a skill explicitly, answer a question and run individual
  project actions. Local work must remain possible without a running Hub and
  without Windmill.
- **Factory**: the same project capabilities are executed along a production line.
  Windmill controls the process. The engine checks evidence, limits and approvals.
  The owner can step in when decisions are open.

Both ways read the same Git revision. A local trial creates neither an approval nor
binding check evidence. When switching to the factory, the owner chooses a commit.
The factory checks it again. Differences in runtimes, available tools or permissions
are shown in advance. Private accounts, local approvals and secrets stay outside Git.

## What belongs where?

| Area | Responsibility |
| --- | --- |
| Production line | The resolved `factory.yaml` defines order, model, limits, skill selection and permitted actions per station. |
| Project harness | The startup versions `factory-interface.yaml`, skill packages, scripts, tests, architecture context and further project actions together with its code. The interface maps stable names to the concrete resources and commands. |
| Runtime | An adapter passes the selected skill to the supported agent runtime. The executor checks permissions, logs calls and limits output. |

A new project action needs no special case in the Hub. Interactive use and the
factory use the same project entry point. Local agents may use their own references
to the package for this. Do not maintain a second copy of the skill content in the
template or in Windmill.

## Explicit activation as the goal

For single files, the worker appends skill text to the prompt. The harness activates
[directory packages](../project-harness.md) explicitly. `skills.grilling` is a
built-in instruction. Local Codex imports store individual Markdown files. These
remain recognizable as text instructions. They provide no evidence that a runtime
has activated an installed skill.

A package comprises the entry point, references, scripts and assets under a checked
project root. Its hash also covers the accompanying files. Paths outside the root and
forbidden links are rejected. The station selects an ID and a type of use.

- **Required** means explicit activation before the domain work. If the adapter does
  not support it, the preflight ends before the model call. Without confirmation, the
  station stays blocked.
- **Available** initially means only an ID and a short description. The agent
  activates the package when needed and loads references selectively. The report
  distinguishes offered, requested, confirmed and failed.

A locally selected Grill me package should thus enable the same questions as in a
factory run. An activation proves only the call. Whether the questions settle an open
product decision is something we assess separately.

`before` and `after` remain fixed steps. Proposed `tools` allow targeted calls of
named actions during the work. The executor checks station permission, arguments,
working directory and limits. A free shell can bypass these limits and must not be
available in a restricted profile. A skill grants no permissions. `checks` run
independently on the commit to be checked. A test call by the agent never replaces
them.

## Windmill as the executor

Before every extension, check the build, OSS edition, worker tags and effective
permissions. Keep using existing flows, loops, pauses, schedules, secrets and job
logs. Control uses `factory-control`, project work `factory-work`. The tags determine
delivery. Isolation and access must be checked in addition.

Try native agents with script tools and filtered HTTP MCP in read-only mode first. A
tool resolves the permitted project action at the pinned revision. The agent receives
only the result it needs. Do not send complete repositories or skill catalogs to the
model. Use parallel steps only for independent checks, and technical retries only for
safe, repeatable operations.

Git workspaces, package resolution, budget pauses, approvals and evidence per commit
stay in the Hub until the pilot shows equivalence. These rules protect the project
revision and the owner's decisions. No second job queue and no second workflow
generator.

## Comparison and adoption

For each trial, pin the following separately: product base, approved order, resolved
line including model and defaults, harness including dependencies, runtime and
external scoring. Store Git origin and content hash for both line and harness. Two
repositories are not necessary for this. In fresh local copies, allow only the chosen
difference. Block the comparison if dependencies are unclear or there are further
changes.

| Question | Production line | Harness |
| --- | --- | --- |
| Does an additional review help? | Add review | identical |
| Does a better TDD skill help? | identical, same skill ID | Change package |
| Does a different model help? | Change model | identical |

Scoring, starting task and budget stay the same. When project tests change, an
independent behavior test stays pinned. Show cost, tokens, time, rework and false
alarms next to quality. Unknown values stay unknown. No trial publishes results or
changes a running order. The owner decides on adoption. The write path from ADR 0006
stays limited to the two contract files. Changes to packages, scripts and tests follow
the project review.
