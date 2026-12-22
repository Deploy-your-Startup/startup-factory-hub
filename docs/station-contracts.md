# Stations and project functions

This guide describes the **standard line** of a factory. Windmill executes the
production line saved for the respective order. It selects actions by ID. Each
startup defines the corresponding programs and arguments in
`factory-interface.yaml`. A project without an interface stays visible in the
Factory Hub. The first order requires a valid contract.

## Edit a factory's standard line

If there are several runs, a click in the Factory Hub leads to the factory
overview. From an order you reach it with **Go to factory**. Choose **Standard
line**, then **Edit line** in the designer. If a portfolio import is clearly
assigned, the factory can also show a [portfolio line](portfolio-pilot.md) for
direct or prepared orders. It uses the imported playbook.

The preview resolves the project functions without starting a model call or an
order. **Apply line** saves changes for new orders and attempts on this factory's
standard line.

For a versioned example, add the options to the `factory.yaml` of the portfolio
or the startup.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    line:
      plan_review: true
      split_build: true
      review: true
      second_review: true
    limits: {rework: 1}
    stations:
      implement:
        instructions: Implement the API and the corresponding tests.
      frontend:
        instructions: Use the finished API and check the form in the browser.
      second_review:
        instructions: Check error cases and accessibility in particular.
```

- `plan_review` toggles the plan check before the human approval. The approval
  remains mandatory in every line.
- `split_build` divides the implementation into two consecutive jobs.
  `implement` takes on the backend. `frontend` continues from its revision. Both
  use the project's approved write paths. Separate instructions define their
  tasks.
- `review` and `second_review` select the code reviews. At least one must stay
  active. Each receives the successful checks of the current round. The second
  opinion looks at the checked revision independently. In the designer you can
  choose a separate model for each job.
- `limits.rework: 1` allows one more round after the first attempt. Findings
  restart the implementation. All checks and active reviews must pass on the new
  revision. With `0`, the order ends at the first finding. A result branch
  requires an unbroken chain of successful checks and all selected reviews.

### Choose station IDs

In the playbook, a station can have its own ID and its own label. `role` assigns
it the task from the feature template. Existing playbooks with the previous IDs
need no `role`.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations:
      owner_confirmation: {role: approval, label: Confirm the order}
      regression_audit: {role: verify, label: Check for regressions}
```

References to `approval` and `verify` in the same line are resolved to the chosen
IDs. The approval and the final check keep their tasks. An additional check
action assigned by the project remains required when editing in the Hub.
`inherit_checks: true` in a saved Hub station takes over the actions from the
selected project revision. New IDs and settings apply from the next attempt.

The standard line uses a plan review, one shared build and one code review. The
four options select supported Windmill steps. Custom executable station types,
arbitrary transitions and a model budget billed in dollars are currently not part
of these options. Limits for time, model calls and rounds are available for the
runtime.

## In the startup

A minimal example needs only one executable test script.

```yaml
version: 1
actions:
  checks.test: {argv: [./test]}
```

A more detailed interface can offer further functions. A check can also
[describe its tests](verification-evidence.md#describe-the-projects-own-tests).

```yaml
version: 1
resources:
  testing.review-policy: {path: docs/testing.md}
actions:
  setup.local: {argv: [./scripts/install]}
  checks.unit: {argv: [./scripts/check, --ci], report: build/junit.xml}
  checks.browser: {argv: [./scripts/browser]}
```

The same startup's own `factory.yaml` selects the functions and changes the
settings of individual stations.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    acceptance: local
    limits: {rework: 3}
    stations:
      approval: {wait_seconds: 86400}
      implement: {agent_turns: 60, step_seconds: 1800}
      verify:
        setup: [setup.local]
        checks: [checks.unit, checks.browser]
        on: {failed: {to: stop}}
      review:
        inputs: [testing.review-policy]
        instructions: Check the tests first.
```

The variant `plan` takes over the acceptance conditions of the approved plan.
With `local`, the AI stations assess the result branch on the basis of local
evidence. The choice grants no approval to publish. A failed check still prevents
the result branch.

## In the portfolio and the Factory Hub

Every startup has its own `factory.yaml` and `factory-interface.yaml`. The files
are normally created by the startup template. The workspace contains no shared
`factory.yaml`. If an older startup lacks the files, the Hub can propose creating
them and save them in its repository after approval.

For each station, **Project & YAML** shows the available actions, documents, the
effective configuration and the Git revision that was read. The chat and designer
prepare a concrete file diff. **Approve and save in Git** writes the reviewed
files to the stated branch. A changed base revision, branch protection or missing
write access prevents this. No second active process definition is created in the
database.

Under **Order & model** you choose provider, model and thinking. In the Hub
configuration, this is `effort` on the AI station. If the field is missing,
`medium` applies. With `null`, the worker sends no level. The available levels
depend on the model. Codex provides supported levels with its model list where
available.

| Applies to | Settings |
| --- | --- |
| All stations | `label`, `step_seconds` from 30 to 3600 for the worker job |
| AI | `instructions`, `inputs`, `acceptance`, `agent_turns` from 1 to 100 |
| Approval | `wait_seconds` from 60 to 2592000 for the human decision |
| Check | `setup` and `checks` in execution order |
| Plan review, check, review and second opinion | For `revise`, `failed` and `revise` respectively, a stop is possible instead of the usual way back |
| Entire standard line | `limits.plan_revisions`, `limits.rework`, `limits.agent_turns`, `limits.step_seconds`, `acceptance` |

In the standard line's designer, the transitions are called `next` and use direct
target names. The project file uses `on` with `to`. The Factory Hub rejects
attempts to bypass approval, tests or review.

## Evidence and a new attempt

The Factory Hub fetches the selected Git ref at every start. It checks the
contracts, resources and action names before the first model call. All `checks.*`
must be assigned, or explicitly allow `selectable: true` in
`factory-interface.yaml`. An action that is only available for selection is not
executed until it is assigned. The worker starts `argv` directly in the fresh
checkout. A failed setup stops the check. If a JUnit report is declared, it must
be generated anew. Errors, a missing report or only skipped tests block the
handoff. Connect trusted projects only. Commands run on the shared worker, which
needs the required tools for every project.

The run records configuration, action arguments, resource paths and Git revision.
Changing the model and thinking in a running order applies only to further visits
to the selected station in this attempt. The worker takes over both values at the
start of a visit and keeps them for all model calls of that visit. A locally
stored contract preview is limited to a direct child commit that only adds the
two YAML files. As soon as the selected branch contains the interface, that one
applies.

If an attempt was aborted after a successful check, Windmill can check the same
candidate again. The Factory Hub compares, among other things, the order, base
commit, approval, specification, write permissions and application files. Earlier
evidence is marked as such. The new attempt needs its own successful checks and a
new review. A manual stop is respected. The format for display and scorers is
described in [check evidence on the station visit](verification-evidence.md).

## Choose skills and inputs by hand

Open an AI station in the designer. **In** lists the skills, project files and
scripts before the step. **Out** shows the scripts after it. In the **Skills &
inputs** tab, click the entries in the desired order and choose **Save
selection**. Deselecting all entries saves an empty list. **Project & YAML** shows
the exact IDs and allows further changes to the station instructions. Apply or
discard an open chat preview first. In a run, the station menu shows the selection
for this attempt.

On a local Compose start, the Hub imports the SKILL.md files from the direct
subfolders of `$CODEX_HOME/skills` (by default `~/.codex/skills`) and
`~/.agents/skills`. To update without a restart, run
`python3 windmill_factory/local_skills.py` in the Hub directory and reload the
designer. The files are kept as private copies, versioned by content, in the Hub's
data directory. Old selections stay pinned to their version. To switch, deselect
the previous entry and select the new one. Linked skill folders are allowed.
Linked files, hidden folders and accompanying files are left out. The maximum is
twelve skills and 48,000 characters in total per station. Use only trusted skills
without credentials. The text of the selected skills goes to this station's model
provider. A Git project cannot activate local skills on its own.

## Change the line in conversation

Select the whole factory or one station in the designer. For example: “Use Grill
me in the plan review, add a second opinion and allow two rounds of rework.” The
agent proposes changes. The Hub generates the line from them and shows the
difference from the saved revision.

- **For one order only** opens the order description. At the start, the reviewed
  settings apply to this run. A new attempt uses the default valid at that time
  again. An outdated proposal must be renewed.
- **Approve change and save in Git** writes the displayed diff to the selected
  startup repository. A shared workspace template is neither edited nor read for
  missing values.
- For new project functions, the chat adds `interface_additions` to the preview.
  The diff also shows the complete `factory-interface.yaml`. After approval, both
  files are saved in the same commit. Existing action IDs must not be replaced
  silently. Check the arguments before applying. The first interface can be
  created this way too.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    limits: {plan_revisions: 3, rework: 2}
    line: {second_review: true}
    stations:
      plan_review:
        skills: [skills.grilling, skills.scope]
        before: [scripts.scope]
        after: []
```

This goes together with, for example, the following `factory-interface.yaml` in
the project.

```yaml
version: 1
resources:
  skills.scope: {path: skills/scope/SKILL.md}
actions:
  scripts.scope: {argv: [./scripts/check-scope]}
  checks.test: {argv: [./test]}
```

`skills.grilling` is the built-in variant for specification and plan review. It
uses the Hub's question path. Single files are text from the base commit.
[Project packages](project-harness.md) support explicit activation and tools. The
owner selects local Codex skills in the designer. An empty list switches off the
respective selection. The scripts run in list order before and after a regular
agent result, including when there are questions. The first script error ends the
station with an error. The result contains the output under `hooks`. Checks at the
check station remain binding.

The browser case in `tests/line-browser.cjs` checks the selection in the chat.
`tests/native/refinement.py` executes a one-off proposal through Windmill and
checks question and rejection. `tests/native/test_coach_contracts.py` also checks
the Git contract, missing skills, script errors and the protection of the last
review.

## A check station of your own before the final check

The [search example](../tests/fixtures/engine-check/factory.yaml) adds
`empty_state` to `workflows.feature.stations`. The builder hands its successful
revision to this station. Success leads on to `verify`, a finding to `rework` or
`stop`. Further checks can be chained on the same success route. The order follows
the transitions. The display name may change; the station ID stays unique in links
and visits. The corresponding
[project action](../tests/fixtures/engine-check/factory-interface.yaml) runs a
test for a search without matches.

The Hub resolves the project files from the pinned Git revision. A missing action
or a shortcut around the approval aborts the start. The preview and new runs use
the same resolved line. After a change, a running attempt keeps its stations,
display names and transitions. During rework, the new candidate passes through
both check stations again.

### Limits beyond one attempt

`limits.budget` and a station's `budget` apply to one attempt. `limits.order_budget`,
`limits.daily_budget` and `limits.codex_weekly_percent` are optional and outlive it. The
Hub resolves them once per attempt into `run.budgets` under `whole-order`, `project-day`
and `codex-week`. These names contain a hyphen, so no station ID can match them. The
retry copies granted extensions from `run.budget_grants`. All scopes pause through the
same `extend_budget` decision. A changed limit does not invalidate an approved plan. See
[the defaults and the owner decision](../README.md#limits-for-the-whole-order-and-the-project).

### Entry point for further lines

The resolved structure contains `start`, `limits` and `stations` ordered by ID.
Every station states `role`, `kind`, `outcomes`, `next` and `advance`. `display`
contains the icon, short name and animation. `retry` assigns a result to a limit
in `limits`. The two end targets are called `complete` and `stop`. Windmill
compiles these details through `flow.definition({"flow": graph})`. Every saved
transition names the visit, the result and its actual target.

`execution.start_record_run(factory_id, graph, actions, values, task)` starts a
line without a project checkout from trusted Hub code. A script receives the
inputs, the previous result and the latest human feedback through `input.json` in
its working directory. The decision is bound to the presented input and the
current Windmill job. The [native example](../tests/native/engine_check.py) uses
this entry point to take a measurement from too little data at first to a repeated
measurement and a human decision.

For the demonstration, install the workspace `engine-a` in an isolated local
Windmill instance with `scripts/install-windmill-native.py`. `ENGINE_DEMO_DATA`
must point to the data directory of this installation. Run
`tests/native/engine_check.py` where the worker can reach the Git repositories it
creates and the local model test double. The test writes the IDs and the resolved
graph to `engine-demo/` in the data directory. Then start the Hub for `engine-a`
and set `ENGINE_DEMO_URL` before `node tests/engine-browser.cjs`. The browser test
checks the preview and opens both visits of the same clickable machine.


### Demonstrate additional checks in the designer

In the standard line, open **Edit line** and add a check. The list offers assigned
`checks.*` from `factory-interface.yaml` and freely selectable check actions from
the same contract. Mark free check actions there like this, for example:

```yaml
actions:
  checks.empty_state:
    argv: [python3, -B, check_empty_state.py]
    report: empty-state.xml
    selectable: true
```

The designer saves stable station IDs. Label and order can change. The resolved
graph places the additional checks between the last build step and the final
mandatory check. The check actions of stations from the project contract remain
required. The preview, the next order and a coach proposal use the same
validation. Attempts that have already started use their saved graph.

With Docker Compose and the local Hub images `startup-factory-windmill:latest`
and `startup-factory-worker:latest`, you can run the synthetic examples in the
workspace `engine-d`. If the images are missing, this call builds them from the
Hub checkout:

```sh
FACTORY_DATA_DIR="$PWD/.local/demo/designer-runtime" POSTGRES_PASSWORD=build-only \
  docker compose build windmill worker
```

If your images have other names, use `ENGINE_D_WINDMILL_IMAGE` and
`ENGINE_D_WORKER_IMAGE`. The Compose file uses its own database and writes its
data to `.local/demo/designer-runtime/`. An alternative data path can be set with
`ENGINE_DEMO_DATA`. The ports are bound to loopback and can be changed with
`ENGINE_D_WM_PORT` and `ENGINE_D_UI_PORT`. `ENGINE_D_SUBNET` can set a free local
Docker subnet.

```sh
scripts/engine-designer-demo.sh seed
```

Open the designer address that is printed. Create “Check empty state with JUnit”
with `checks.empty_state`. Optionally, place a second check with `checks.test`
before it. Save and start the order **Search function with rework**. While the run
waits for the plan approval, you can rename the check in the designer. Open the
waiting order through its run link and approve the plan. The first visit reports a
faulty JUnit report with exit code 0. The rework creates a new candidate, and the
second visit shows the passed report with the new commit. In the coach, **Skip
approval** shows a rejected shortcut and **Name check with coach** a valid preview.

For the integration with A and B, run the following with Playwright installed:

```sh
npm ci
npx playwright install chromium
scripts/engine-designer-demo.sh verify
```

The call runs `tests/native/engine_check.py` and both browser tests. It uses the
real Hub interface and real Windmill jobs, Git commits and check programs. The
model responds through a local test double. The screenshots are stored under
`.local/demo/`, and the IDs of the factory and run to demonstrate are in
`.local/demo/designer-runtime/designer.json`. The workspace stays available for
the preview. Another call creates fresh synthetic projects.

### Optional project command isolation

In the designer, select a machine and open **Sandbox**. Review the Git diff before
saving. The default is off. Existing orders keep their saved line. In a startup
playbook, set defaults on the feature line and override individual fields at
a station. A station list replaces the corresponding line list.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    sandbox:
      enabled: false
      image: null
      network: {mode: unrestricted, allow: [], deny: []}
    stations:
      implement:
        sandbox:
          enabled: true
          network: {mode: restricted, allow: [registry.npmjs.org]}
      verify:
        sandbox:
          enabled: true
          network: {mode: disabled}
```

- **Unrestricted** uses Docker's bridge. **Offline** uses Docker's network
  `none`. **Restricted** uses an isolated IPv6 bridge and an HTTPS CONNECT proxy.
  Commands must support `HTTPS_PROXY`. The proxy accepts exact lowercase hostnames
  on port 443, resolves public IPv4 destinations and gives deny precedence.
  An empty allow list permits no tunnels. Lists apply only in restricted mode.
  The proxy checks the CONNECT destination. It cannot inspect encrypted traffic,
  distinguish tenants sharing an IP or enforce URL paths.
- Each project shell command, setup action, hook or check gets a fresh container
  with a copy of the checkout in `/workspace`. Only workspace files carry over.
  Git metadata, host mounts, worker credentials and the Docker socket stay out.
  Commands that require Git history, system-wide installs across commands or
  services in the worker need adaptation. The default image is the local worker
  image. Use a locally installed, trusted image with the required programs
  for `image`. A digest pins its content. Images are never pulled by the runner.
- Windmill still runs the shared Bash entry point. Its script annotations would
  also isolate the Hub's own Git and provider access and cannot express a domain
  list per invocation. The Compose launcher therefore starts a local Docker
  runner for project commands. Model traffic, Hub operations, publishing and
  independent local CLI invocations remain outside this policy. Only use trusted
  projects and images. An operator who can change the playbook can disable
  isolation. This is not a multi-tenant security boundary.
- A missing runner, unavailable image or unsupported network configuration stops
  the command. Restart the Hub to reconnect the runner. Restricted mode needs
  Docker support for isolated IPv6 bridges. Keep the queue under the private
  Compose data directory. Each sandbox has a 1 GiB memory limit and one CPU.

### Plan review

A reviewer groups concrete blockers in the first review. A blocker identifies
an agreed requirement that would fail, an impossible implementation or check,
or a mandatory constraint violation. The next review checks the corrections.
An unresolved blocker can still stop the line at the configured revision limit.

The reviewer returns separate arrays of strings in `blockers` and `findings`.
Only suggestions belong in `findings`. An explicit empty blocker list with
suggestions proceeds to the configured pass route, normally owner approval.
A nonempty list requires revision even if the reviewer also returned pass.
Older responses without a classification retain their original route.
The Hub carries suggestions across approval in `context.plan_advice` for the
builder. They cannot change approved scope or replace verification.
