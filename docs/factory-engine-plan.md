# Open up the Factory step by step

Work plan for [ADR 0004](adr/0004-factory-engine.md). The following orders document how the
parallel work was originally divided. The executable examples are in the
[search tour](../demos/engine-search/README.md), the [station contract](station-contracts.md)
and the [comparison of review variants](review-comparison.md).

## How do we recognize a better line?

Suppose a search should show matching entries and give an understandable hint when there are
zero matches. The existing tests check only the case with matches. All are green. The review
overlooks the second requirement.

1. **Establish.** The worker reports the checks actually executed. A missing mandatory report
   blocks immediately. Even if the checks are green, domain evidence can be missing.
2. **Assess.** After completion, a separate scorer reads the approved plan, the diff and the
   available test evidence. For every scenario it names the reference and gives reasons for
   its verdict. In the example, the case with matches is supported and the empty state is
   open. Missing evidence does not prove a product error.
3. **Check.** A human inspects the references and first compares the verdicts with some cases
   they have assessed themselves. A false positive suggests a better evaluation rule. A
   repeatedly overlooked edge case supplies a hypothesis about the production line.
4. **Try one change.** In the review, variant B requires a test reference or a concrete
   finding for every scenario ID. Variant A stays unchanged. We play through the same tasks
   with the same base, the same model versions, limits and evaluation rule in separate
   working directories. No push, PR or deployment.
5. **Decide.** A behavior test held back in advance checks the empty state independently of
   the scorer's verdict. For each task we compare, over several repetitions, the confirmed
   gaps, false positives, aborts, rework, runtime and cost including scoring. If only the
   score rises, we keep A. Only if the benefit is reliable and within the cost agreed
   beforehand does the owner decide on B.

### First scorer for requirement evidence

| Verdict per approved scenario | Meaning |
| --- | --- |
| Supported | An executed test checks the expected behavior at the revision concerned. |
| Open | The available evidence covers the requirement only partly or not at all. |
| Contradiction | The observed behavior contradicts the requirement. |
| Unknown | Material is missing, the evaluator fails or the reference cannot be verified. |

The report shows the number per verdict and the specific scenario IDs. An unknown result stays
visible. A high average must not hide a critical scenario. Save the run, revision, evaluation
rule with version, model, references and reasons separately from the original run. A new
verdict does not overwrite an old one. The first evaluation runs locally on synthetic
examples. Later, the owner's approvals apply to data access, model calls and cost.

## Vertical slices

Every slice delivers a visible benefit from entry point to result. A, B and C can start at the
same time. D needs A and B, E needs A, F needs C. G checks how everything works together. When
shared entry points change, the additions stay small and the domain logic stays in each
slice's own modules.

| Strand | How we recognize progress |
| --- | --- |
| Engine | A newly named check works without a new hard-coded station name. Independent evidence explains the block. Two variants can be compared. |
| Deploy Your Startup | With the same factory, the owner can deliver a feature and take an experiment to a reasoned decision. |

The following orders refer to the Factory Hub, its `AGENTS.md` and ADR 0004. Each thread works
on its own branch in its own worktree, on the shared revision with its prerequisites. Every
slice contains real integration scenarios, browser cases for visible changes and an example
that can be demonstrated. Test data stays synthetic. Run Windmill tests with a shared
workspace one after another or isolate them completely. No paid model calls and no external
deliveries from the examples. Open a draft PR for each slice and name passed, failed and
skipped checks.

### A · Your own check station from draft to run

```text
In startup-factory-hub, implement slice A from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
As the owner I want to insert another real check under its own ID and with its
own name, see it in the factory and run it. Deliver the path from the v1
configuration through preview, saved graph, Windmill job and real visits to the
clickable machine. As the example, use “Check empty state” with ID empty_state
and action checks.empty_state before the final check. Remove the wiring of the
standard line from the generic path. Separate ID, role, kind, permitted results,
target and display. This separation must also support renamed stations and more
than one additional check. Use the same resolved line for the execution and the
existing views. Keep the existing rendering. Create a general path for agent,
human and script that the second line can use too. Ensure stable IDs, valid
targets and limited return paths.

Show success, failure with rework, a missing action before the first model call
and a forbidden shortcut around the approval. Old v1 lines and running attempts
stay usable. Deliver an example and browser case for preview and actual history.
You are responsible for line.py, factory_config.py, contracts.py, flow.py,
execution.py, factory-view.js and run-status.js. Hand the integrated graph and an
example call over to D and E.
```

### B · Why the handoff is blocked

```text
In startup-factory-hub, implement slice B from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
As the owner I want to see the exact failed mandatory check and revision for a
red run and, after a correction, receive only the newly checked result.
Encapsulate the evidence in worker.py, delivery.py and a module of its own. Use
the existing station visit as the data source. Extend the existing check detail
view with a compact explanation showing action, exit code, report, revision and
possible next action. Show no secret data or unfiltered output. Leave the line
structure and the general renderers from A unchanged.

In a temporary Git project, show: agent reports success with exit 1; exit 0 with
a faulty, old or completely skipped JUnit report; a new commit with old evidence;
and a successful second attempt. No faulty case may deliver. Test the real worker
and the visible reason in the browser. Keep the evidence readable for the scorer
without introducing a second log.
```

### C · Find missing requirement evidence

```text
In startup-factory-hub, implement slice C from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
As the owner I want to evaluate a completed run and see which approved scenarios
stay open despite green tests. Deliver a separate, read-only evaluation with a
versioned evaluation rule, an entry point that can be called locally and a report
accessible in the Factory. Use the search case above. Distinguish objective data
from the optional model verdict. Show scenario ID, verdict, reference and reason.
Check invented or missing evidence and failure of the evaluator. No verdict
changes approvals, the run or publication. Use a local test double for model tests
and mark example data.

Own the evaluation module, its tests and a separate report view. Use existing run
data and do not depend on A or B. Deliver a documented call and an example result
for F.
```

### D · Change the line in the designer and recognize it in the run

```text
In startup-factory-hub, implement slice D from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
After A and B. As the owner I want to select, arrange, name and save the additional
check station in the designer and see the real line before the start. Use the shared
graph and the evidence. Coach proposals also go through the same validation. A
running line stays stable after editing. In the browser, show the check, rejection
of a bypass, the return path and success with real execution. Remove remaining
hard-coded assumptions in the designer and display; keep old links, zoom, animation
and the mobile view. Show the examples from A and B together.
```

### E · Take a product experiment through the same factory

```text
In startup-factory-hub, implement slice E from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
After A. As the owner I want to define a success criterion for a second line,
record an observation and decide whether to continue. Use the existing Sprowi
measurement logic, the same core and the same factory view. Example with ten
agreed trials and three desired actions. First show too little data, then a result
that can be evaluated and a human decision. The number is an example and stays
configurable. The line creates no branch, PR or deployment. No special branch by
line name in the engine. Prove start, cancellation, continuation and completion in
a browser test. Document remaining couplings. Use separate modules for the product
process and coordinate the entry point with D.
```

### F · Compare two review variants

```text
In startup-factory-hub, implement slice F from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
After C. As the owner I want to use the same search case to see whether a better
review instruction makes a difference. Deliver an executable local A/B comparison
with a view in the Factory. Use fixed Git revisions, the same model, the same limits
and the same scorer version. Isolate repetitions and use a held-back behavior test.
For each task, show real measurements, unknown cost, false positives and aborts.
Also show the case in which only the score rises. No automatic adoption and no
external actions from trial runs. Mark the difference between a reproducible demo
with a local model double and an empirical statement about real models.
```

### G · Integration and a Factory that can be demonstrated

```text
In startup-factory-hub, implement slice G from docs/factory-engine-plan.md
according to ADR 0004 and the plan's shared requirements.
After A to F. Integrate all slices in a separate worktree. In an isolated local
Factory with synthetic projects, show all six cases through the same navigation.
Prove every step with a reproducible entry point, a view from the running app and
the actual test results. Check the existing feature line, the second line, old
attempts, a renamed station, failed evidence and explicitly disabled publication.
Register new tests and document the demo. Only after this check, derive a landing
page preview from the proven functions.
```

## Follow-up check after v2026.12.13.19

The first acceptance added up individual demonstrations. It noticed neither the gap between
an additional mandatory check and the evaluation nor the change of test environment in the
review comparison. For the next acceptance, the same run must cross the following boundaries.

| Area | Evidence for acceptance | Counter-check |
| --- | --- | --- |
| Line and display | Changed station ID through configuration, preview, Windmill, actual visit and history | A foreign ID must replace neither the approval nor a mandatory check. An old attempt keeps its line. |
| Check and deliver | The additional and final checks provide separate evidence for the delivered revision | Failed, skipped and outdated checks block the handoff. Rework invalidates old evidence. |
| Evaluation | From a completed run, the owner can locally create a new report with sources for both checks. Earlier reports stay readable. | A test marker alone does not prove product behavior. Missing data and other revisions stay recognizable. No model call or write access to the project. |
| Actual changes | In monitoring, the attempts of the same order lead to their runs. History, rework and measured time stay verifiable. | Different orders, missing time values and open attempts must not create an apparent improvement. |
| Joint demonstration | One local Hub address for a custom check, rework, experiment, evaluation and comparison with an independent behavior test | A higher score alone changes neither line nor approval. Data from the demonstration stays separate from real orders. |

Before publication, we check the integrated revision against [ADR 0004](adr/0004-factory-engine.md)
and the counter-checks again. Completion also includes matching the version of the running Hub
and a separately authorized repetition run. An open approval stays visible as such. A new
attempt says something about its result only after measurement. Benchmarks and the observation
of a single order stay separate.
