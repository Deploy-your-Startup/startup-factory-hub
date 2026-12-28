# Requirement evidence for a completed run

In the factory, open a completed run of the standard line and choose **Requirement
evidence**. **Evaluate locally now** saves a report without a model call. The report
shows the approved plan revision, the evaluated revision, the check visits, the known
exit codes and the verdicts per scenario. If there are several evaluations, you can
switch between the saved reports.

## Evaluate locally

Run the command in the Factory Hub checkout with the Hub's Python dependencies. The
environment needs read access to the run's Windmill workspace (`WM_BASE_URL`,
`WM_WORKSPACE`, `WM_TOKEN`) and the same data folder (`FACTORY_DATA`) as the worker. The
command reads the local Git objects there. In a container installation, use the mounted
worker environment for this.

```sh
.venv/bin/python -m windmill_factory.requirement_evaluation RUN_ID
```

The command prints the path to the new JSON file under
`$FACTORY_DATA/evaluations/RUN_ID/`. The Factory reads this folder through the
access-protected Windmill action `run_evaluations`. Approval, run data, Git refs and
publication stay as they are. Every evaluation gets its own file.

The optional model evaluator uses an explicitly selected local OpenAI-compatible endpoint
without credentials. It receives the scenario text and at most short test excerpts read
from the checked commit. Without this option, the evaluation takes place entirely in the
Hub. If the endpoint fails, or a reference is missing, invented or unsuitable, the model
verdict is unknown. The rule verdict stays visible.

```sh
.venv/bin/python -m windmill_factory.requirement_evaluation RUN_ID \
  --model-endpoint http://127.0.0.1:8000/ --model local-evaluator
```

## Evaluation rule `requirement-evidence` v2

The rule reads `specs/feature/spec.md` at the approval commit and verifies its saved
digest. A heading such as `#### Scenario: SEARCH-MATCH — Matching entry` supplies the
stable ID. For older headings without an explicit ID, the line number stays visible as a
reference and the verdict is unknown.

1. The rule reads the current successful sequence of checks and reviews from the saved
   process, including additional check stations. Every receipt must match the frozen
   action, the visit and the delivery commit. For runs without a delivery commit, all
   checks and reviews must have checked the same Git content outside the internal station
   reports. If receipts are missing, invalid or outdated, the verdict is **unknown**.
   Earlier rounds are not used even if they checked the same delivery commit. If a check
   lacks the list of test cases, existing assignments stay visible. Scenarios without a
   reference then receive the verdict **unknown**.
2. A JUnit entry with an explicit scenario ID proves the recorded test execution. The
   reference consists of visit, action, checked commit, report path and scenario ID.
   Without a verifiable test source, the scenario stays **open**, even if the test passed.
   If Python source coordinates are present, for example in the pytest report format
   `xunit1`, the rule checks at the Git revision whether the located test reports the ID
   through `record_property("factory.scenario", "SEARCH-EMPTY")` and contains an
   assertion. The verdict **Test assigned** proves the execution and the explicitly marked
   test source. Whether the assertion checks the domain requirement completely remains to
   be assessed. If a reported source position cannot be verified in the checked revision,
   the verdict is **unknown**. The report keeps the proven check visit.
   For any other language or runner, the project describes its tests in
   [`tests`](verification-evidence.md#describe-the-projects-own-tests). The rule then
   finds the ID and the declared assertion text in the checked commit.
3. Historical check visits can contain a complete, verbose log of a directly configured
   `pytest` action. The rule assigns simple test functions defined at module level through
   `test_scenario_search_match` and checks the file path and line in the Git object. Dots
   and hyphens in the ID become underscores. Class-based or parameterized tests, shell
   wrappers and other runners need the structured JUnit scenario IDs for a reliable
   assignment. For a passed historical test with a proven test source and assertion, the
   verdict is **Test assigned**. Here the assignment is based on the test name. For a
   failed historical test, the report shows the reference and the result **FAILED**. The
   verdict is **unknown** because the log does not show whether the domain assertion was
   executed. Without an assigned test, the scenario stays **open**.

The optional model compares the verified test excerpt with the requirement. A domain
verdict of **Supported** needs a separate model verdict with at least one verifiable
reference from an assigned, passed test. The Hub does not submit a failed historical test
with an unclear cause to the model for assessment.

## Search example

```sh
PYTHONPATH=. .venv/bin/python tests/native/requirement_demo.py
# Automated browser run with Chromium
npm run test:requirements
```

The first call creates a new synthetic Git project and executes the resolved graph from
the specification through approval, implementation and project check to the review and
local completion. Model stations use a local test double. Then open the loopback address
that is printed. The second call checks the same Factory interface with Chromium and
stores `example-result.json`, `report-desktop.png` and `report-mobile.png` under
`.local/demo/`. The demo uses a local Windmill transport double and real Factory action
handlers. It uses its own data folder. The browser run uses the active virtual Python
environment or the checkout's `.venv`. `FACTORY_TEST_PYTHON` can specify a different
interpreter.

| Scenario | Rule verdict | Reference |
| --- | --- | --- |
| `SEARCH-MATCH` | Test assigned | `fixture-verify / checks.test`, `results.xml`, `test_search.py:4` at the checked result commit |
| `SEARCH-EMPTY` | Open | Approved plan, `specs/feature/spec.md:10` |

For your own comparisons, the JSON file contains report schema `1`. For the same
comparison, use the same `rule.id` and `rule.version`. Version 1 rated JUnit markers alone
as **supported**. Save `revision` and `approved_revision` for each run and match on
`scenarios[].id`. `scenarios[].rule` and `scenarios[].model` each contain `verdict`,
`reason` and `evidence`. `counts.rule.linked` counts the assigned tests per scenario. The
optional `counts.model` counts `supported`, `open` and `unknown`. The field `contradiction`
is kept in the format for saved reports and existing evaluations. `example: true` marks
synthetic data. The local search run does not measure how meaningful a real model is.

## Factory Engineer

Open **Factory Engineer** on a completed or stopped feature order. A stopped order in a connected conversation offers the same action in its thread. The channel returns selected findings and a scenario count without model calls. For a turn limit, review saved changes and compare a trial at the same limit. Use the Hub for proposals, trials and adoption. Requirement evaluations still need a completed order.

The local analysis reads the
approved plan and test receipts again without starting an agent. It lists unresolved
scenario IDs and measured rework, waiting, human decisions and model usage. Reported
and estimated costs are separate. Missing or partial totals remain unknown. Tool
denials count dispatch decisions under a tool policy. They are separate from human
decisions, which already include owner responses. New runs keep totals beyond the
last 200 events. Older runs with a full event buffer have unknown totals.

The previous attempt appears only for a completed predecessor in the same factory,
project and order with matching task, Git base, approved plan digest, entry point
and evaluable evidence. Check the models, revision and configuration fingerprints.
Several variables can differ. Use **View saved comparisons** for independent behavior
results from a controlled trial when available.

**Prepare agent request** opens an editable draft. Sending it uses the selected
model and may cost money. The agent can refine instructions, add named actions for
existing project commands in factory-interface.yaml, append checks in factory.yaml
or enable a second review. It cannot implement missing scripts in this mode.
The Hub validates process files in a temporary Git checkout without executing
the proposed commands. Review the exact commands and their effects before
authorizing a trial or applying the diff. An Engineer trial starts a fresh order for the same task and Git base.
It needs fresh plan approval, may use paid models and uses the project's worker
permissions. Remote delivery and automatic follow-up are off. Its report compares
the original run separately, even if plans or scenario sets differ.
Applying a proposal writes the reviewed files to the configured project branch.
A changed base requires a new proposal. Existing attempts remain unchanged.

Coverage includes tests/native/test_coach_contracts.py (both files, failed
permission changes and stale proposals), tests/native/tool_gate_live.py (real
Windmill decisions) and tests/requirement-report-browser.cjs (mobile and desktop).

### Cause, Hub report and memory

An answer of the agent starts with the **Cause**: a gap in this line, a defect in the Factory
Hub, a product defect, an outage or not established. The Hub shows only evidence it could find.
For a Hub defect, open **Report for the Factory Hub** and copy the text. The Hub sends nothing.
Check it for private details first, because Hub issues are public. A change to the line is
refused for a Hub defect or an outage.

**Earlier improvements of this line** lists earlier findings, whether the owner adopted the change
and how its trials ended. The agent receives the same list. Deleting the chat removes its entry.
Conversations from before this version are not included.

The agent reads the guides and code of the installed Hub. `scripts/start-compose.py` passes the
Git commit as `HUB_REVISION`. Other installers can set the same variable for the image build.
Without it a report says that the revision is unknown.

### Reviewing the conversation

The local analysis counts results. It does not read what was said. Choose **Review
conversation** to have an agent check one run against fixed rules: clear questions,
listening to the owner, own research, consistent findings, honest reports, fit with the
repository and the plan. The [rule texts](../windmill_factory/conversation_review.py) are
the single source.

The Hub hands over all questions, answers and station results in order, plus a list of the
recorded agent sessions. The agent reads the sessions itself. Nothing starts before you
send the prepared request. It uses the selected model and may cost money. A run without
any recording is refused before a model call.

Every problem names its passage. The Hub looks the quote up in the recording. If it is not
there, the finding is shown as **Unclear**. This confirms that the passage exists, not that
the judgment is right. Read the passage before changing the line. A proposal from the review
follows the same limits as any other Factory Engineer proposal.

The review covers one run. Each stored session entry ends after 40,000 characters, and the
agent sees where a recording was cut. Messages in Slack count only when they reached the
Factory as an order or an answer. Under a tool policy, tool arguments are not recorded.

### Reviewing recurring issues

Open a completed or stopped standalone feature attempt and choose **Factory Engineer**.
**Across project orders** counts distinct orders in the same factory and project.
It includes terminal attempts across historical line versions. A successful order has
at least one completed attempt. Trials, examples, record workflows and linked inputs
are excluded. Multiple retries of one order cannot trigger an instruction change.

Windmill runs the internal **review_lines** script hourly at minute 17 UTC on
**factory-control**. It saves an aggregate snapshot when a project crosses another
multiple of ten orders. It reads recorded outcomes without resolving provider secrets.
No model session, Git write or trial runs on the timer. The interactive report always
recomputes current findings. Windmill owns scheduling and job history. Grouping by
order, matching station roles and filtering retries require the Factory run records.

**Preview line improvements** uses local rules when two or more independent orders
show planning stops after revision requests, failed checks or review revisions, or
an implementation turn limit. A limit finding only applies at the same active limit.
The draft appends instructions to existing agents in the selected startup's complete
factory.yaml. Review the saved diff, base revision and existing rules for overlap.
The original gates, models, budgets and commands stay in place. A changed Git base
requires a fresh proposal. Starting a trial and applying the draft remain separate
owner decisions. Use **Prepare agent request** for optional model-assisted work.

Line versions show measured attempts against the thresholds saved with each version.
Test linkage requires an individual evidence evaluation. Visual checks still need
passing receipts for the same revision and the required image evidence. They supply
no test cases and do not invalidate a separate JUnit inventory. Missing reports on
ordinary checks still make the inventory incomplete.

### Measuring line changes

Open **Factory Engineer** on a completed or stopped feature attempt. **Station details
across this order** includes every recorded terminal attempt with the same order ID.
**Line versions** groups the same project and factory by the saved flow fingerprint.
Trials are separate. A first pass means an initial attempt completed without rework.
A station pass counts the first visit per attempt with a pass outcome. Questions,
revisions, rework, model recovery and worker redelivery are distinct signals.
Per-success means include retries and show how many successful orders have complete
measurements. A missing predecessor excludes the order from that version’s mean.

Windmill supplies scoped resources, jobs and scheduling. The Hub joins receipts
to visits because a resumed model can span two native jobs and a successful job
can still request changes. The Engineer receives summaries without prompts, raw
errors or credentials. With the pinned Codex 0.167.0, the adapter requests experimental raw events.
It drops raw items at the input boundary and reads usage only for the matching
thread and turn. The ordinary thread total is a fallback. The adapter waits
at most one second within the request deadline and never answers a tool for
accounting. Recheck this experimental contract when updating Codex.
A model reported at Codex thread start can be superseded
by a reroute. Older receipts cannot reliably distinguish requested and reported
models. Model time includes adapter overhead. Resumed usage covers all recorded
calls after recovery, not just the first fallback request. Missing usage remains
unknown. Only recorded receipts count towards measurement coverage.

Add an optional benchmark under the existing feature in the startup’s factory.yaml.
Keep the existing start, stations and transitions.

```yaml
workflows:
  feature:
    benchmark:
      tasks:
        empty_search: Show a useful empty state when search returns no matches
      scorers:
        min_linked_percent: 100
        max_rework: 0
        max_retries: 1
        max_interventions: 3
        max_tokens: 300000
        max_seconds: 900
```

Task names identify exact order text. Use a matching original order, review a
proposal and start a separate trial from that order to reuse the task and Git base.
Repeat for each named case. The task list scores the latest trial and its original source per named task,
or the latest recorded attempt when there is no trial.
The current thresholds apply to both sides. By default the report checks completion,
zero rework and 100 percent assignment. A link does not establish test quality.
Retries count model continuations and worker redeliveries. Thresholds are inclusive.
Unknown values cannot pass. Deltas require the same approved plan digest, entry
point, base, task and evaluable evidence. Different plans remain side by side.
Scorers never execute commands, approve work or change delivery. A proposal and
each trial still need an operator. Review the evidence before applying changes.
