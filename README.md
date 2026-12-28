# Factory Hub for Windmill

The **Factory Hub** shows all factories on a zoomable board. A **factory**
brings together the available **production lines** and the runs of a project.
Windmill controls planning, questions, approval, implementation, checks,
rework and completion.

[Project packages, interactively and in the factory](docs/project-harness.md) ·
[Terms and navigation · ADR 0002](docs/adr/0002-factory-hub.md) ·
[Delivery per startup · ADR 0003](docs/adr/0003-startup-delivery.md) ·
[Engine and Open Factory Spec · ADR 0004](docs/adr/0004-factory-engine.md) ·
[English throughout · ADR 0008](docs/adr/0008-english-hub.md) ·
[Native agent sessions · ADR 0014](docs/adr/0014-native-agent-sessions.md) ·
[Import a portfolio and open production lines](docs/portfolio-pilot.md) ·
[AI chooses images for a PR](docs/visual-scenes.md) ·
[Monitoring and line improvement](docs/monitoring.md)

## Send a search function through the factory

What happens when all tests are green and the search still gives no explanation
for zero matches? Try it with synthetic projects and local model responses.

| Question | Where to start | What to look for |
| --- | --- | --- |
| Which test did we forget? | [Search tour with Windmill](demos/engine-search/README.md) → Requirement evidence | There is JUnit evidence for `SEARCH-MATCH`. `SEARCH-EMPTY` stays open. |
| What does a mandatory check for the empty state do? | [Additional checks in the designer](docs/station-contracts.md#demonstrate-additional-checks-in-the-designer) | After the failure, the line returns to implementation. The next check applies to the corrected commit. |
| Does a stricter review instruction help? | [Compare review variants](docs/review-comparison.md) | Behavior improves once. In the counterexample only the score increases. |
| Does the search hint help real users? | [Product experiment](docs/product-experiment.md) | Sample numbers let you practice the decision with too little data and with the goal reached. A claim about the product needs your own observations. |

## Goal for the self-hosted Factory Hub

Every owner runs their own instance. The rebuild follows the [AI Factory product concept](https://deploy-your-startup.com/ai-factory/). The standard line starts with eight stations and can be extended with project checks. A factory can split its build, leave out the plan review and go through one or two code reviews. The following points describe the longer-term goal.

- **One editable line.** A versioned definition determines stations, transitions, models, skills, rounds and budget. The designer and coach show changes as a proposal. Once applied, the line that is drawn and the line that Windmill executes must match. Every run keeps its revision.
- **One interface per startup.** The line requests actions and documents by name. Through its `factory-interface.yaml`, the startup supplies the matching commands, test reports and review rules from a fixed commit. If a required entry is missing, the factory reports it before the first model call.
- **One traceable run.** The owner approves the brief and scenarios before the build. The check runs in isolation on a fresh copy. Every scenario has a passed test. Findings go into limited rework together with their evidence. An independent review comes before the handoff of the checked patch. The owner decides on PR and merge.

For each station visit, the factory should show inputs, the actual steps, outputs and the next handoff. Recorded settings, rounds, time and measured usage make attempts comparable. Missing measurements appear as unknown.

## From wish to order

A rough idea is enough. The standard line starts with a joint brief.
The AI reads the project and asks about open decisions one at a time.
Choose an answer to submit it directly, or type your own. At the scope summary,
choose **Accept** to request the specification or **Request changes** to refine it.
The action is tied to the open question. Typing the button label is feedback.
Reload older tabs after updating.
You decide on the build only after the draft and the optional plan review.

In `workflows.feature.stations.specify` of the project's `factory.yaml`,
`crew: pair` defines the collaboration. `refinement` describes how the
conversation is led, `draft_action` names the request in the history. An empty text
skips this confirmation. With `crew: ai` the specification starts directly. Add
domain requirements under `instructions` and refer to project resources with `inputs`.

Rework passes check output and review findings to implementation automatically.
Builders receive documents named under `rework.inputs` from the first repair on.
`limits.rework` limits the repetitions. The transition target `stop` ends the run at the current station.
The rocket stays there and the run shows the reason. The feedback remains in the history. Older runs keep their revision.

## Connect a startup

[Stations and project functions](docs/station-contracts.md) explains the two
YAML files. New orders need a versioned `factory.yaml` and
`factory-interface.yaml` in the respective startup repository. They determine
its process, actions and evidence.

## Fresh installation from GitHub

Requirements: Git, Python 3 and Docker with BuildKit and Compose 2.17 or later (shared build contexts).

```sh
git clone https://github.com/Deploy-your-Startup/startup-factory.git
cd startup-factory
python3 scripts/start-compose.py
```

On first start, Docker compiles Windmill v1.910.0 from the source revision pinned in [Windmill.Dockerfile](Windmill.Dockerfile) and verified by Git checksum. The first build can take longer and needs space for the Rust dependencies. The server and both workers use the same build result. Once the public package is available for both architectures, `WINDMILL_DIST` in [compose.yaml](compose.yaml) can be set to its immutable GHCR digest.

Before upgrading an existing installation, finish running orders and [make a backup](docs/backup.md). The server migrates the database on start. To return to the previous version, restore the matching data.

We build without Enterprise features. The binary is licensed under the AGPLv3. The [sources and build instructions](WINDMILL-SOURCE.md) are freely available. License texts and notices are in `/usr/share/doc/windmill/`.

The build files that belong to the Windmill package, [Windmill.Dockerfile](Windmill.Dockerfile), [windmill-notices.py](scripts/windmill-notices.py), [windmill.yml](.github/workflows/windmill.yml) and [WINDMILL-SOURCE.md](WINDMILL-SOURCE.md), may be used, modified and distributed under the [GNU AGPL Version 3](https://github.com/windmill-labs/windmill/blob/b809c0bffb5356d8b3554f96725aa12c6f855c25/LICENSE-AGPL). This also applies to the versions of these files in the corresponding package versions. This permission is limited to the files named here.

Then open `http://localhost:8787/` and use the key from `.local/compose/native-ui-token`. The start creates Windmill, persistent workers and the Factory Hub, and installs the scripts and the workflow. You then set up repository connections, accounts and orders in the interface.

The readable native flow definition is in [`windmill/order.flow.json`](windmill/order.flow.json). It is generated from [`windmill_factory/flow.py`](windmill_factory/flow.py) and contains no local script hashes or credentials. The installer provides the referenced scripts. After changing the flow, run `python3 scripts/export-windmill-flow.py`; `--check` verifies that the export is current.

## Open locally

The instance that has already been migrated runs on **port 8787**:

```sh
python3 scripts/open-local.py
```

This opens a personal access link. Alternatively, paste the content of `.local/native-ui-token` into the sign-in field. The previous access key is not valid for the new Windmill connection. The new key may run the Factory Hub's scripts and read job states. It is not an unrestricted Windmill administrator key. The interface stores it only in the browser session.

Restart the existing local installation:

```sh
.venv/bin/python scripts/start-local-runtime.py
.venv/bin/python scripts/serve-local.py --restart
```

Windmill runs on port 8800, its internal worker endpoints on 8801/8802. On the ARM host with 16 KiB pages, this installation uses the QEMU start path that is already set up. `start-local-runtime.py` expects these existing binaries. A new installation uses the Compose route described above.

## Architecture

```mermaid
flowchart LR
    Browser[Factory Hub] --> Web[Static files and API proxy :8787]
    Web --> WM[Windmill API and flow engine]
    WM <--> DB[(Windmill PostgreSQL)]
    WM --> Control[Worker for UI actions]
    WM --> Work[Persistent workers for project work]
    Control <--> Data[(Git mirrors, checkouts, sessions and Codex accounts)]
    Work <--> Data
    Work --> Model[Model provider, Codex or Claude Code CLI]
    Work --> Git[Git repository]
```

- **Interface:** `static/windmill-api.js` maps UI actions to individual Windmill scripts, starts jobs and reads their results. `scripts/serve-ui.mjs` serves files and forwards `/api/` unchanged. It contains no business logic.
- **Flow:** `windmill_factory/line.py` checks the resolved line and its allowed transitions. `windmill_factory/flow.py` generates one Windmill flow per attempt with pinned script versions. The engine checks the result and determines the next station in the saved graph. Windmill executes the corresponding jobs and waits for human decisions. Existing attempts without a graph keep their previous flow.
- **Domain data:** Factories, projects, runs and station visits are Windmill resources. Credentials in them refer to encrypted Windmill secret variables. The run data reflects the visible state. Windmill controls execution and cancellation.
- **Project work:** Every process visit gets its own Git checkout. The worker runs commands directly. There is no additional container per job and no Docker socket in the worker. Git artifacts, conversations and private Codex accounts are on a shared persistent volume.
- **Versions:** The installation stores immutable copies of the application code under `.local/releases/<hash>`. Windmill script hashes refer to these copies. New installations do not change flows that have already started.

The shared worker is the chosen trust boundary. Individual jobs have separate checkouts and cleaned environment variables, but no operating system isolation of their own. This is intended for trusted projects; a shell process has the rights of its worker. The path check protects the Git changes that are taken over and is not an operating system security boundary.

## Using the Hub

### Add files to an order

Choose **Attach files** when you start an order, answer a question or request a plan
change. You can also drop files or paste a screenshot. The Hub accepts every format,
up to 50 MB per file, 20 files and 200 MB per order. Do not attach customer data or
secrets: the files go to the model of each station.

Every agent station can open the original files, including later attempts of the order.
Up to eight PNG, JPEG, WebP or GIF images of at most 4 MB each are also shown directly to
stations with Factory tools. An agent reads PDF, Office, archive, audio and video files with the programs in
the worker image and names each file it could not read. Speech is not transcribed. Attachments never enter the repository or the pull
request by themselves. Deleting the order deletes its files.

Uploads need the passwordless local Hub. A remote or managed installation does not
offer them yet. See [ADR 0015](docs/adr/0015-order-attachments.md).

### When a station is interrupted

Open the run status or **View process & reason**. After a technical stop, both
show the affected station, a narrowed-down cause and the next step. Free-form
error messages from commands and provider responses are not carried over. If a
connection was lost, first check whether a job is still working in Windmill.
**Try again** creates a new attempt, provided there is no successor yet.

If Windmill delivers the same job again, it remains a single station visit.
Before the internal push, the Hub saves the checked commit and the result in the
Windmill resource of the visit. After an interruption it compares this state
with the Git mirror. If the branch differs, the takeover stops. Without a saved
result, the Hub sets the interrupted checkout aside and starts from the saved
input commit. Model calls and project commands can run again in that case. The
usage so far is kept.

### Recover a slow or overloaded Codex station

Recovery is opt-in. In the Hub's private data directory, create
`model-recovery.json` with station keys and exact primary model names. For example:

```json
{
  "orders": ["example-order"],
  "stations": {
    "specify": {
      "primary-model": {"fallback": "alternate-model", "response_seconds": 120}
    }
  }
}
```

Use the original order ID to include its later attempts. Omit `orders` for all
orders. The Hub snapshots these settings when it creates a feature attempt.
Omit `fallback` to retry the same model. The response limit defaults to 120
seconds and accepts 30–600 seconds. A manual station model change disables
this policy for subsequent visits in that attempt.

On a capacity signal or response timeout, the native Windmill loop waits ten
seconds and schedules one continuation per visit. A capacity signal also puts
that account and primary model on cooldown for two minutes for opted-in work.
A slow response alone does not affect other orders. The worker checks the
alternate model and thinking level against the same account. Login, quota
and billing errors do not trigger a switch. Each native job has its normal
station limit. Usage and budget checks stay with the original visit.

Independently of this setting, the Hub repeats a Codex request up to two times
when the connection breaks, Codex itself stops or the provider reports a server
error before the response has changed any file. Limits,
sign-in errors and other answers from the provider are not repeated. All calls
share the station's time limit and appear separately in the usage.

Windmill owns scheduling and human gates. A job retry alone cannot restore
an agent's conversation. The worker therefore saves the messages and completed
tool results privately before each model request, then checks the visit and
input commit before continuing in the same checkout. This only covers controlled
model interruptions. Worker loss and new attempts follow the Git recovery rules
above. Keep the data directory private. Checkpoints may contain project files.

The run summary shows the model response limit or retry countdown. Open the
visit for the initial queue, model calls, retry wait, station time and human
wait. Station time includes model calls and retry waits.

### From the Factory Hub to a run

Search with **Find factory** or open the **List**. If there are several runs,
clicking a factory first opens its overview. It shows the production lines and
the open orders. **Your turn** shows questions and approvals, **In progress**
shows active and waiting jobs. **History** contains results, stopped runs and
earlier attempts. If there is a single current run, you open it directly. If two
lines are available and there is no run yet, you choose the line in the overview.

**Go to factory** takes you from the order or the designer to the overview.
**Standard line** opens the designer, **New order** the corresponding form.
For connected startups, **Idea development** leads to the shared idea line with
a fixed project focus. **Review order** keeps the plan review available against
the local Git revision. In the central idea workshop you choose between new
startups and an existing project. The [portfolio guide](docs/portfolio-pilot.md)
describes the assignment.

### Schedule production lines

Open **Schedules → Create schedule** in the designer, in idea development or in
the order check. For each schedule you choose weekdays, local time, time zone,
order or research request, model provider, model and optional limits for tokens
and API equivalent in euros per run. Several schedules allow different times
and orders. New schedules start paused. **Activate** shows the next start.
Changes and deletions let orders that have already started continue.

Windmill runs the schedules of the local workspace even when the browser is
closed. The Hub must be running. Research and plan review also need the
[local Sprowi worker](docs/sprowi.md) to be connected. The schedules are in the
data volume under `schedules/`. For the start, Windmill receives only an ID and
revision. If the connected project changes, the standard schedule needs to be
confirmed again. An open predecessor of the same standard schedule prevents the
next start. Approvals still apply.

In `factory.yaml`, an AI station needs only, for example,
`review: {model: claude-sonnet-5-5}` under `workflows.feature.stations`. At the
start, the Hub uses the default provider, which must support the selected model.
Adding `provider_id` next to `model` selects another connected provider. A running
order keeps its selection.

Without a model choice, the line defaults apply. An explicit choice on the
standard line applies to all AI stations of the run. The budget is checked
between model calls. One call can exceed the limit. When the limit is reached, a
standard run pauses. Sprowi stops in that case, or when the required usage data
is missing. The API equivalent is an estimate based on the stored model prices.

### Through the Factory Hub with Sprowi

[Migrate an old Factory and connect daily idea research](docs/sprowi.md)

**Campus** shows all factories on one continuous factory floor. Zoom with the
mouse wheel, two fingers or **+** and **−**. Dragging or the arrow keys move the
entire campus. **Fit all** or **0** shows all factories again. **Night shift**
switches the lighting. **Back to board** returns you to your own layout. The
browser remembers the chosen view.

Click Sprowi to open his speech bubble. **Tour** goes to open questions and
approvals first. **Next** takes him to the next factory. Depending on the
factory, he offers **Open factory**, **View production lines**, **Open run** or
**View runs**. Close the speech bubble to end the tour.
With reduced motion he switches directly to the next factory.

**Ask Sprowi** or the `/` key shows the factories by urgency. Sprowi understands
local commands and uses the status data of the entire board. For example, you
can enter the following.

- “What needs me?” shows open decisions and stopped runs.
- “Show me Kursplan” goes straight to the matching factory.
- “Take a look at the factories” starts an automatic **inspection round**.
  Sprowi visits up to three factories and then reports where you are needed.
  **Pause** ends the inspection round at the current factory.
- “Idea for Kursplan: Assign free places by link” prepares the handoff to
  Kursplan. Under **Own idea** you can also choose a new factory as the
  destination.

The earlier German commands still work.

While the Factory Hub is open, Sprowi reports new questions, approvals, stops
and results. The notifications stay in this tab. Selecting a hidden factory
clears the board filter. Sprowi does not approve plans or start orders on his own.

With imported ideas, **Get ideas** opens the idea workshop. Choose **Use idea**,
then a connected factory or **New factory**. A new factory is created only with
**Create factory**. You can choose an existing repository or connect one later.
Sprowi copies the title and file path into the order draft. Add the details
before starting. Drafts stay in the open tab and are lost on reload.
The tour uses the existing status data and starts no AI orders.

### Create, archive and delete factories

**New factory** accepts a Git address or an existing connection. With a
connected project registry, the Hub adds the startup to `projects.yaml` when it
is connected. A name alone creates a draft in the Hub. Without a project
registry, repository connections also stay local to the Hub.

Under **Factory properties** you can archive a factory, or delete it permanently
after entering its name. Both actions remove the corresponding entry from
`projects.yaml` and the factory from the active overview. Under **Project
registry → Manage factories and open archive** you can restore an archived
factory with its previous settings and project fields. End open standard runs
and running portfolio orders first. The Hub aborts if connections are ambiguous.

Deleting removes the factory, its standard runs, station visits and associated
Hub chats. The Git repositories, local project folders, deployments, previous
portfolio receipts and Windmill job logs are kept. The registry check may report
a remaining checkout as unregistered.

- **Local portfolio** with `--portfolio` uses the local portfolio worker. It
  updates the file in the working directory and also re-reads changes made by
  the CLI. Committing and pushing the local Hub changes remains up to the owner.
  After an update, the local worker must also run the new code. New entries need
  a GitHub address.
- **Linked Git registry** uses the selected branch. The Hub creates a commit and
  pushes it without force. A changed revision or missing write access causes an
  error. Refresh the project registry before trying again. GitHub SSH addresses
  in the YAML are translated to HTTPS addresses for connecting.

Git and Windmill save separately. If the connection is lost after writing, check
the registry revision and the factory in the Hub. The tests in
`tests/native/test_catalog_edit.py`, `tests/native/registry.py` and
`tests/native/browser.cjs` check Git conflicts, restoring, re-importing and the
name confirmation in the browser.

### Connect projects

Under **Project registry** in the Factory Hub you connect a Git repository that
contains a `projects.yaml`. Enter the Git address, the branch and an access
token if needed. The import reads the `projects` list with `name`, `repo` and
optionally `ref` (default `HEAD`). It leaves out `tooling`. For a local
repository too, the committed revision of the selected branch counts.

While the overview is open, the Factory Hub refreshes the registry at most once
per minute. **Refresh projects** reloads it immediately. Existing factories are
reused based on repository and branch. Names, configurations and runs are kept.
For new factories, the import enters the Git address. Connect the repository
before the first order.

A saved registry token can be reused only for project repositories on the same
HTTPS host and port. Windmill stores tokens encrypted and does not return them
to the interface. An empty token field keeps the access to the unchanged
registry. You can remove it with the checkbox.

After a retrieval error or invalid YAML, the last successful overview is kept.
Imported projects that were removed disappear from the board. Their factories
and previous runs remain accessible in the sidebar. Manually created factories
also stay visible on the board.

Connect a repository, set up model access, describe the order and approve the reviewed plan. Comment windows, Enter to save, Shift+Enter for line breaks, file markers and compact approvals are kept. The approval is checked against the exact plan digest. An outdated plan is not approved.

ChatGPT device code sign-ins run through the Codex CLI in their own Windmill job: prepare the code, copy it to the clipboard, then “Continue to OpenAI”. Waiting, status queries and completion work through separate script calls. Cancelling ends only the corresponding sign-in process. The actual account approval still takes place at OpenAI.

A Claude subscription works through the unmodified Claude Code CLI in the worker image. Under
**Configuration → Connect provider → Claude subscription**, choose **Continue with Claude**, open
Anthropic and paste its one-time code into the dialog. Use localhost or HTTPS. The browser encrypts
the code for the waiting Windmill job before submitting it because Windmill retains job inputs.
Only that job holds the temporary private key. It sends the code to the CLI through standard input.
Claude Code keeps the credentials in the shared data directory under `claude/`. If already signed in,
choose a model directly and select **Use**. The terminal command remains under **Advanced**.
The Hub never uses the tokens for requests and reads
them only to redact them from conversations. Claude Code answers
one step at a time without its own tools, settings or skills, and the Factory executes the requested
tools with the same permissions and approvals as for other providers. Each Hub owner signs in with
their own account; see [Anthropic's terms](https://code.claude.com/docs/en/legal-and-compliance).
The plan's limits apply. For API billing, connect **Claude / Anthropic** with an API key instead.

Checks run with the tools of the persistent worker. A missing command or a detected execution problem is treated as an environment problem and is not masked by repeated code rework. By default, the Hub opens a draft PR against `main` for GitHub projects after successful completion.
The GitHub access needs write permission for Contents and Pull requests. The result station
links the PR and allows another attempt after transfer errors.
By default, the [product review](docs/product-review.md) saves only the decision. Optionally, a line can merge the PR or close a draft after confirmation. Local Git projects keep manual branch transfer.

### Configure publication

Every startup defines these values in its own `factory.yaml`.
The initial files are normally created by the startup template.
The example shows the defaults for GitHub. In an existing file, it is enough to
adjust `publish` in the existing `workflows.feature` section.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    publish: {mode: pull_request, automatic: true, draft: true, target: main}
```

| `publish.mode` | Completion |
| --- | --- |
| `none` | Feedback after the review, without a result station or result branch |
| `local` | Checked branch in the Hub, without a push |
| `branch` | Push the checked branch, without a PR |
| `pull_request` | Push the branch and open a GitHub PR |

Let an agent write the title and description. It reads the pull request template, the
Git conventions, `AGENTS.md` and the delivered diff. It has no tools and cannot push.
Bind planning files only if their content may be paraphrased in the pull request:

```yaml
result:
  kind: agent
  label: Write and open the pull request
  inputs: [specify.proposal]
  instructions: Fill in every section of the pull request template.
  on: {pass: complete, failed: stop}
```

With `kind: script` and private planning files the title stays the generic "Update project".

With `automatic: false` you start an external publication manually from the result.
For local Git sources, pushing the branch stays manual. The modes `none` and
`local` do not allow a push there either. The choice applies to new attempts.
“Project & YAML” in the designer shows the effective delivery.

Change these settings in the designer under **Factory properties → Delivery** or on the
delivery station. The form covers mode, target branch, draft, start, planning documents,
the author of the pull request text and its instructions, `title_types`, `ci`, `ci_failed`
and `require_scenarios`. It offers only what the line supports and explains the rest. You
review the diff of `factory.yaml` before it is saved. Comments and formatting around the
changed values stay. Edit `branch_prefix`, `commit_prefix`, `body`, `notes_resource`,
`preview_resource`, `on_accept`, `on_reject` and new stations in the YAML.

Every startup has its own `factory.yaml` and `factory-interface.yaml`.
The Startup Factory repository contains the project registry and tooling, not a
shared process file. The chat and the designer read only the process from the
startup's selected Git branch. Before saving, they show the repository, branch,
base commit and the exact file diff. Only the approval writes a commit. If the
branch has moved on in the meantime, the proposal must be reviewed again. Branch
protection and missing write access are shown as errors; there is no silent
database fallback.

A project without a committed factory.yaml has no feature line. Start with the
complete file supplied by the startup template. The Hub can help configure a
missing action interface. Older inherited configurations can be inspected for
migration only. Commit the full graph before starting another order.

The feature starts at the project's `start` station. Every transition,
including a retry or a question, comes from the project file. Here is a
complete local workflow using the project's `checks.test` command.

```yaml
version: 1
workflows:
  feature:
    start: implement
    publish: {mode: local, automatic: false, draft: true, target: main}
    limits: {rework: 1}
    stations:
      implement:
        kind: agent
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        checks: [checks.test]
        on: {pass: review, failed: implement}
      review:
        kind: agent
        on: {pass: complete, revise: implement, questions: implement, failed: stop}
```

A failing check or a requested revision returns directly to the builder.
The last successful review keeps the checked commit locally. A question
suspends the order in Windmill. The answer resumes the declared route.

Omit publication to run without delivery. Local and remote delivery require
verification of the exact candidate. Remote publication also requires an
explicit handoff. The Hub rejects unknown operations, unbounded cycles,
unreachable stations, skipped declared gates and unsafe write paths.
An omitted planning output creates no files. To use OpenSpec or a custom
format, [declare the files or directories and their consumers](docs/adr/0010-station-inputs-and-outputs.md).
Old attempts keep their saved graph and planning format.

See the [complete maintenance example](examples/maintenance/factory.yaml).
Every station declares its kind and transitions. The engine validates them
against its safety policy and binds the approved commands from the interface.
The following fragment names the separate PR author session and optional
GitHub checks. Merge fragments in this guide into the project file.

```yaml
publish:
  mode: pull_request
  automatic: true
  draft: true
  target: main
  body: $summary
  ci: [Tests, Browser]
  title_types: [feat, fix, docs, chore]
stations:
  publish:
    role: result
    kind: agent
    on: {pass: complete, ci_failed: rework, failed: stop}
```

The agent writes the title and description from repository guidance, the
change summary and the results of the verified checks, including passed and
skipped test counts. Only the publisher can push the verified
commit. With `ci` configured, Windmill runs push and CI as separate jobs using
the connected project's token. Grant Actions read access. Enter exact workflow
names. Missing runs time out after 30 minutes. Failed workflows, changed heads
and unavailable checks never count as a pass.

The Hub checks the text before it opens the PR. Every heading of the project's
pull request template must be filled in. Sections with checkboxes always come
from the template, unticked. `title_types` requires a title such as
`feat(ABC-1): add search`. The author gets each problem back and can correct it.
Text that still breaks a rule stops the line without a PR.

The delivered commit carries the same title. `commit_prefix` is added only when the
title names no type itself. Everything else in the commit stays as checked, and the
order records the checked commit as `verified_sha`.

`ci_failed` is optional and needs `ci`. When all listed workflows have finished
and at least one failed, the names of the failed jobs and steps go to that
station. The line then builds, checks and reviews again and updates the same PR.
Each return counts against `limits.rework`. Without a round left, or after a
cancelled workflow, the PR stays open with a message. The Hub replaces only the
commit it published itself. A commit by someone else blocks the update. The
Factory Engineer reports every failure that the line's own checks missed.

Earlier Hub configurations remain saved but no longer take precedence for
connected repositories. In the YAML editor they can be loaded as a draft and
adopted into Git after review. If publication was previously local only, to a
branch, or only after manual approval, the Hub blocks new runs until the affected
settings (`mode`, `automatic`) are set explicitly under `workflows.feature.publish`
in the startup. `mode: local` or `mode: none` is enough to rule out external
publication. The Hub continues to save conversations, approvals, evidence and
the fixed process configuration of each order. Orders that have already started
do not change.

[Decision and acceptance scenarios](docs/adr/0006-process-files-in-git.md)

Internal station reports and patch copies stay in the Hub. By default, the
generated plan also stays internal. With `planning_documents: include`, the Hub
adds it to the checked branch. `branch_prefix` and `commit_prefix` define the
naming conventions. `body` is a text template for GitHub. Available variables are
`$title`, `$summary`, `$files`, `$checks`, `$notes`, `$run_id` and `$sha`.
A literal dollar sign is written as `$$`.

For recurring PR notes, a startup can for example register the resource
`release.notes: {path: docs/review-notes.md}` under `resources` in
`factory-interface.yaml` and set `notes_resource: release.notes` under
`workflows.feature.publish`. The content appears in the PR through `$notes`.
Choose only texts intended for publication. The checks come from the startup's
assigned actions. Raw logs stay internal.

For older runs without a separately checked delivery commit, start a new
attempt. With an identical base, task, approval and check environment and
unchanged checked code, the attempt begins with new checks and a new review. A
changed publication setting alone does not require a new implementation.
Existing PRs are not overwritten.

### Link results

Open **Link results** in the designer of a Git factory, activate the integration
line and save. Select two completed runs of the same factory. The Hub checks the
handoffs and pins both delivery commits. The same selection opens the existing
attempt. A new attempt takes over the sources and by default needs a new plan
with approval.

Optionally, the line starts automatically after every two new checked handoffs.
Earlier results can still be selected manually. Integration runs do not trigger
further integration themselves. The setting is off by default for each factory.

In the factory overview, the **Integration line** card shows the number of
stations and open runs. A click opens the active run or, when idle, the
selection of results. The run view shows the sources and the **Combine**
station. After the approval, or after both source approvals have been checked,
Git combines the changes. The implementation resolves text conflicts and checks
how the changes work together. The run stops on ambiguous file operations or
conflict markers in the finished change. The standard line's selected checks,
reviews and handoff rules apply to the combined revision. A shared PR contains a
newly checked delivery commit and refers to both sources. The original branches
and PRs are kept. If the target branch moves on before publication, a new
attempt is required.

#### Take over the approvals of both sources

Next to `workflows.feature` and the delivery, a startup's own `factory.yaml` can
contain a separate line for deliveries that have already been checked. The
following example extends the existing `workflows` section.

```yaml
workflows:
  integration:
    approval: source_approvals
    start: analyze
    stations:
      analyze:
        uses: analyze_conflicts
        on: {pass: implement, questions: analyze, failed: stop}
      implement:
        uses: merge_candidates
        on: {pass: verify, failed: stop}
      verify:
        uses: feature.verify
        on: {pass: review, failed: implement}
      review:
        uses: feature.review
        on: {pass: result, revise: implement, failed: stop}
      result:
        uses: feature.result
        on: {pass: complete, failed: stop}
```

The Hub binds both human plan approvals to the selected Git revisions. If
evidence is missing or the plan no longer fits, the integration stops. The
conflict analysis can ask a question if something is unclear and continues after
the answer. A new brief and a second plan review are not needed. Tests and
review run again for the combined change. The normal rework limits apply here
too.

The line needs a shared build and an active handoff. The IDs for build, checks,
reviews and handoff follow the standard line. Additional mandatory checks must
be listed in the same order with `uses: feature.<ID>`. Without this section, or
with `integration: false`, full planning applies again. The delivery rule
determines separately which results reach the integration.

### Give a startup several lines

A startup can declare any number of complete lines in its `factory.yaml`. Each
order runs on one of them. This shortened example adds a line for small repairs.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    label: New feature
    # … the complete feature line
  bugfix:
    label: Quick repair
    start: fix
    limits: {rework: 1}
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      fix:
        kind: agent
        role: implement
        on: {pass: verify, failed: stop}
      verify:
        kind: script
        checks: [checks.test]
        on: {pass: complete, failed: fix}
```

The complete file is in [examples/lines](examples/lines/factory.yaml). With more
than one line, the order form and the designer show **Production line**. The
order keeps its line for every retry. `feature` is preselected if it exists.
Line names use lowercase letters, digits, `_` and `-`.

A workflow called by another one with `uses: workflow` handles its result and
accepts no orders. Schedules and external channels use `feature`, or the only
line. See [ADR 0011](docs/adr/0011-project-lines.md) for all rules.

### Choose the language agents use with you

Set `language` at the top of the startup's `factory.yaml`. Use the English name.

```yaml
version: 1
language: German
# Fragment of the project workflow
workflows:
  feature:
    # … the complete feature line
```

Every line of the startup then asks questions and writes summaries, findings and
planning documents in this language. The factory chat uses it too. Without the
setting, agents use English. Interface, station IDs and status values stay as
they are. Code, commits, pull requests and product text follow the repository's
own rules. See [ADR 0012](docs/adr/0012-owner-language.md).

### Control the handoff by check result

In its `factory.yaml`, a startup can define which route a checked delivery
commit takes. The designer shows the possible routes under **Standard line →
Link results**. In the order you see the stations actually visited, their
results and the respective target.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations:
      result:
        on: {pass: merge_probe}
      merge_probe:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
```

The existing station `result` provides the checked commit. `merge_probe` and
`combine` are freely chosen station names. Only `uses` determines which
operation runs. Every edge may also use the longer form `clean: {to: publish}`.
The existing stations for approval, tests, review and limited rework keep their
mandatory routes.

- `publish` and `complete` finish the check. The existing publication setting
  still decides between local completion, branch and pull request. The rule
  grants no merge or deployment approval.
- `stop` halts the delivery. Manual publishing stays blocked too. Technical
  errors must lead to `stop`.
- `workflow` can call the integration line. Only a Git conflict supplies the two
  required inputs. The source run shows the start and links the new run. Only
  the configured approval and fresh checks with a review make `completed`
  possible. With `completed: stop`, the combined result stays local as well. A
  further attempt keeps this decision rule.

#### Insert another station

For example, to always keep infrastructure changes local, replace the entry at
`result` in the example and add `scope`. The other stations stay as they are.

```yaml
      result:
        on: {pass: scope}
      scope:
        uses: changed_files
        paths: ['deployment/*', '.github/workflows/*']
        on: {matched: stop, unmatched: merge_probe, failed: stop}
```

One match is enough. The check compares the delivery commit with its base and
considers both paths for renames. Matching is case-sensitive. `*` matches any
number of characters including slashes, `?` one character. This is a delivery
rule, not a write permission.

Before the start, the Hub checks all targets, results and inputs. The delivery
part allows only reachable, cycle-free routes with at most 64 stations and at
most one integration station. The operations run in the Windmill completion step.
The integration gets its own Windmill run. A new operation type needs an
implementation in the Hub.

#### Call your own production line

In the factory overview you can pan and zoom the [isometric factory floor](docs/adr/0005-isometric-factory.md).
Select a machine to see its possible outputs. The map shows the current
configuration. An individual run keeps the route it had at the time.

This example for a project file combines the delivery check in a line of its
own. If there is no conflict, the order goes straight to completion. Only a
conflict starts the integration line.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations:
      result:
        on: {pass: handover}
      handover:
        uses: workflow
        workflow: release
        on: {completed: publish, failed: stop}
  release:
    label: Delivery
    start: merge_probe
    stations:
      merge_probe:
        uses: git_merge
        on: {clean: publish, conflict: combine, failed: stop}
      combine:
        uses: workflow
        workflow: integration
        on: {completed: publish, failed: stop}
```

Named lines run within the same order. They can call further lines. On success,
processing continues at the caller's `completed` output. The limit of 64
stations includes all resolved calls. After an asynchronous integration, only
completion or stop is possible.

`git_merge` compares results that are still up for delivery. If GitHub confirms that a
conflicting result's PR was closed without merging, that result no longer counts as a
conflict. A failed lookup, a reopened PR or a changed revision keeps the conflict.

#### Turn an experiment into an order

Add the following entry under `workflows`, on the same level as `feature`.

```yaml
  experiment:
    on:
      approved: {workflow: feature}
```

After a successful measurement and confirmation, you can start one separate
feature order. It goes through the regular approval and checks. Use
`approved: false` to switch off an inherited handoff.

#### Inheritance and earlier rules

In the complete Hub document, the new stations are under `routing.stations`,
with `routing.start: merge_probe` instead of `result.on.pass`. This form is also
allowed under `workflows.feature.routing`. Use only one notation per level. The
project can replace an inherited rule as a whole or deselect it with
`routing: false`. The designer settings for linked results then apply again.
Existing `release_check` rules and saved runs remain valid.

#### How the Git comparison decides

The `git_merge` operation compares the new revision with the latest checked
results of other orders with the same factory, repository, target branch and base
commit. Inputs that have already been used are skipped. The comparison uses the
local Git history. The status of external PRs is not queried. Changes in the same
file can also be free of conflicts. This check does not detect content that is
incompatible without a Git conflict.

- `clean` performs the configured handoff or halts it with `stop`.
- `conflict` can start the integration line or halt the handoff. If there are
  several conflict partners, a human decides on the selection.
- `failed` blocks publication. A check that failed for technical reasons is not
  evidence of a conflict.

PRs that already exist stay open. The integration line starts no further
integration. The run view shows the decision and the target. For these attempts,
the rule replaces automatic pairing.

### Edit the standard line

Choose **Standard line** in the factory and **Edit line** in the designer. The
preview shows the stations and transitions of your factory. Split the build into
backend and frontend or request a second opinion. Define how often a change may
go back for rework. The human approval, the project checks and at least one code
review remain mandatory. The line applies to new orders and new attempts only
once you apply it. Running orders keep their previous line.

In the designer you choose the access, the model and **Thinking** for each AI
station under **Order & model**. Without a setting of their own, new orders and
attempts use `medium`. Choose **Model default** if the provider should determine
the level itself or the model does not support thinking levels.

In the run, the station list shows the model and thinking. Click an AI station
and then **Change** to save both values for this run only. The change takes effect
on the next visit to this station. The values of every visit stay visible under
**View process → Result & visit details**. For older and finished runs, **Change
default** opens the settings for new orders and attempts of this factory.

**Project & YAML** contains instructions, evidence and limits. The
[configuration guide](docs/station-contracts.md) explains how to version the line
in the portfolio or in the startup and how the settings work together.

## Private Kubernetes pilot

See [offline command runners](deploy/runners/README.md) for the optional synthetic server test. Local Compose keeps its existing execution path.

## Persistent workers with Docker Compose

```sh
python3 scripts/start-compose.py
```

Compose starts PostgreSQL, Windmill, persistent project and control workers and the static interface. The first installation replaces the Windmill default password and sets up scripts, flow and UI access. Data is stored under `.local/compose`; the UI key there is also called `native-ui-token`.

RAM is set on the worker, for example in `.local/compose.env`:

```dotenv
FACTORY_WORKERS=4
FACTORY_CONTROLS=2
FACTORY_WORKER_MEMORY=2g
FACTORY_CONTROL_MEMORY=512m
```

Then run `docker compose --env-file .local/compose.env up -d worker control`. Changes can restart workers; finish running work first. Windmill starts one worker per container. The defaults allow up to 8 GiB across four project workers and 1 GiB across two control workers. The memory values apply **per container**. When upgrading, check the previous values in `.local/compose.env` so that the total limit does not multiply unintentionally. For memory-intensive jobs you can reduce the number and increase the memory per container.

Before a station starts an agent session or project checks, the Hub needs 5 GB of free space on Docker's disk and on
the disk with the Factory data. With less, the order stops, names the reason and uses no tokens. It also stops when a
check runs out of space, instead of sending the code back for rework. Free space, for example with
`docker builder prune`, then use **Try again**. Interrupted checks repeat on the finished build. Set another
limit with `FACTORY_MIN_FREE_GB=8` in `.local/compose.env` and run `scripts/start-compose.py` again. `0` turns the check
before a station off.

`Worker.Dockerfile` contains Python, Node/npm, Git, Codex, mise, uv and basic build tools. Project-specific services or additional system packages must be added there. Local Git sources must be mounted at the same path for the Compose workers; alternatively, use HTTPS remotes. `HOME` is on the executable persistent volume, not on a `noexec` tmpfs.

The Compose configuration has been validated. A complete rebuild of this image was not carried out on the present host; the migration in operation was checked with the local Windmill workers.

## HTTPS and certificates in the worker

Windmill starts jobs with a cleaned environment. The installer therefore passes the certificate paths explicitly into the scripts: `SSL_CERT_FILE`, `SSL_CERT_DIR`, `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE` and `NODE_EXTRA_CA_CERTS`. Without an explicit SSL setting, on Linux it uses the existing system certificate store `/etc/ssl/certs/ca-certificates.crt`. Certificate and host name verification stay enabled.

If you use your own certificate store, set `SSL_CERT_FILE` to its absolute path before the installation. The file must be available on all workers involved; with Compose, the CA must be installed in the worker image or mounted there. Missing explicit paths abort the installation. Run the installer again after changes. Flows that have already started keep their script version; restart an order that stopped because of certificates as a new run with **Try again**.

## Update the installation / import existing data

```sh
.venv/bin/python scripts/install-windmill-native.py --workspace factory --data .local
```

The installer uses an existing `WM_TOKEN` or signs in with the local Windmill administrator account. `--base-url` and `--password-file` allow a different instance. `--import-legacy` takes over the existing `.local/factory.sqlite` once, without overwriting existing native records. Stop the old server first so that no further writes take place.

The completed local migration took over **1 project, 2 factories, 7 runs and 65 process visits**. Historical runs are not restarted automatically. The waiting run `86966163c39a` is archived with its original status; “Try again” can give it a new Windmill run with a new plan approval. Git mirrors, artifacts and account data stayed in their previous locations.

The database image and the previous state are stored locally under `.local/before-native-windmill/`, the removed backend code and its old tests under `.local/retired-factory-backend/`. These directories contain private data and do not belong in a public repository. The new runtime no longer uses the old SQLite file.

See [private planning files and directories](docs/adr/0010-station-inputs-and-outputs.md#private-planning-inputs-across-an-approval) for a brief without OpenSpec, explicit inputs and private storage.

## Archive a stopped order

In the factory overview, choose **Archive order** next to a stopped order or delivery.
All attempts and their evidence stay in **History**. Archiving leaves the run state
unchanged. A new attempt can appear above the map again.


## Checks

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check windmill_factory tests/native
npm run test:evidence
npm run test:browser
```

`npm run test:status` checks the rendered rocket during verification retries,
handoff and rework. It checks button spacing and horizontal overflow in stopped,
approval and handoff dialogs at 320, 390 and 1440 pixels. Inspect the screenshots
in `.local/` alongside the [factory design rules](docs/adr/0005-isometric-factory.md).
CI runs these scenarios with synthetic API responses in Chrome.

`node tests/factory-floor-browser.cjs` also checks the factory overview in CI.
The test reads the expected lines from a resolved YAML configuration and compares
names and IDs with the factory floor and cards, and their number with the
counter. It checks direct question and approval access from the floor, line cards
and attention list, Back navigation, and explicit editing on desktop and mobile.
For multiple open orders, the line shows a choice with pending decisions first.

`test:evidence` opens the [check evidence](docs/verification-evidence.md), the
evaluation and the review comparison in Chromium. The local model and Windmill
test doubles are sufficient for this. The
[search tour](demos/engine-search/README.md) additionally starts its own Windmill
instance with two example factories.

For the tour and both idea handoffs, `node tests/sprowi-browser.cjs` is also
sufficient once the development dependencies and Chromium are installed. This
browser test uses local responses at the Windmill interface.

The integration tests need the running local Windmill instance. They use only the separate workspace `factory-native-test`, temporary Git repositories and local model/Codex test doubles. They test real native jobs and flows: planning, approval, outdated decisions, questions, plan revision, rework, loop limit, cancellation, forbidden write paths, device code sign-in and the browser connection. No paid model calls are made.

If the browser is installed separately, set `CHROMIUM_PATH`. The comment and status browser tests use controlled domain data through the interface's real native API connection.

## Requirement evidence

Open a completed run and choose **Requirement evidence → Evaluate locally now**.
The Factory reads the plan, the Git revision and the last valid chain of checks.
It saves a separate report in the Hub without starting a model or changing an
approval. **Test assigned** leads to the source of the test. The verdict on the
actual behavior stays separate.
[Guide and limits of the evaluation](docs/requirement-evaluation.md)

### Compare earlier attempts

Under **Monitoring** you can select a factory. The table **Attempts of the same
order** links the immediate predecessor and its successor. Compare rework,
duration, interventions and Git base. Note the entry point below the run ID.
Re-entering with a checked candidate saves the planning time. A single faster
repetition does not prove that the line has improved. Missing measurements are
shown as a dash. Open attempts are marked. Without linked attempts, the table is
omitted.

## Compare review variants

The [local comparison demo](docs/review-comparison.md) shows paired review
attempts for the same search in the Factory. It shows the score next to a
held-back behavior test, false positives and aborts.

## Product experiments

The [product experiment](docs/product-experiment.md) has its own reproducible
browser test with real Windmill jobs and a local demonstration.

## Usage of a run

For new runs of the standard line, the header shows tokens and API equivalent.
Open the display for totals per station, and the station for model, duration and
individual calls. The view refreshes with the run every five seconds. Another
visit to the same station is included. A new attempt has its own totals. The
designer and connection tests run outside the order.

For each call, the Factory stores a local record under `jobs/<step>/usage/`
without prompt, response or credentials. Input includes cache reads and writes,
output includes reasoning where reported. Missing details may be contained in
the totals. Missing totals or prices appear as unknown or partial. After a
cancellation, responses may still be outstanding. For Sprowi, the available
totals appear in the report after the plan review and in the idea workshop after
new research.

The [price catalog](windmill_factory/usage.py) contains selected standard prices
for text in USD per million tokens, with a five-minute cache write duration for
Claude. Sources are the [OpenAI model pages](https://developers.openai.com/api/docs/models/gpt-6.2-sol),
[Claude pricing](https://platform.claude.com/docs/en/about-claude/pricing) and the
[ECB reference rate of 11 December 2026](https://www.ecb.europa.eu/stats/exchange/eurofxref/shared/pdf/2026/12/20261211.pdf).
Prices and exchange rate are versioned manually in the catalog. The standard line
saves the revision at the start. The API equivalent is an estimate without
special rates, long-context surcharges, tools or taxes. Reported USD amounts and
credits appear separately. Calls through Claude Code count against the Claude plan
and show only the API equivalent.

Tests for these processes are in `tests/native/smoke.py`, `tests/native/login.py`,
`tests/native/test_station_effort.py`, `tests/native/test_portfolio_review.py`
and `tests/status-browser.cjs`. Real billing is not part of the tests.

## Budgets and pauses in the standard line

In the designer, open the factory or an AI station and choose **Budget**. You can
limit tokens, euros or both per attempt. Empty fields inherit the defaults. Without a
default there is no attempt limit. Under **Budgets for this run** you can change
individual values for a new order. A repetition starts these attempt counters again
with the original order settings. Approvals for them apply only to the current attempt.
The [limits for the whole order](#limits-for-the-whole-order-and-the-project) stay in
place across repetitions.

Example for a startup's `factory.yaml`, with freely chosen amounts

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    limits:
      budget:
        max_cost: 10
        max_tokens: 750000
        warn_at_percent: 80
    stations:
      implement:
        budget:
          max_cost: 6
          max_tokens: 500000
```

The euro amount is based on the API equivalent of the call or, if no price is
available, on the reported USD cost. The rate stays fixed for the attempt. The
display warns from 80 percent by default. Repeated visits to the same station are
counted together. For each run, Windmill executes the standard line's model calls
one after another. The Hub checks the limits before and after each call, including
each repeat after a lost connection. **A single call can exceed the budget.** The
provider's billing may differ. A failed call without usage does not reach a limit. The
display lists such calls as unmeasured. The limits for repeats and restarts bound them.

As soon as a limit is reached, the run waits for up to 30 days under **Your
turn**. The worker frees its slot. The checkout, conversation, model response
that has not yet been executed and progress stay saved in the private runtime.
The file `jobs/<step>/budget-resume.json` contains the context for resuming and
does not belong in the repository. Enter new totals above the usage for all
limits reached, or end the run. If measurements are missing for a limit, you can
explicitly lift this limit for the rest of the run or end the run. Plan approvals
stay separate. Old runs, the designer chat and standalone Sprowi jobs keep their
previous rules.

### Limits for the whole order and the project

These limits apply to every new attempt, also without any configuration:

| Limit | Default | Counts |
|---|---|---|
| Whole order | 20 million tokens | All attempts of the order |
| Project | 40 million tokens in 24 hours | All orders of the project, so a follow-up order gets no fresh budget |
| Restarts | 2 per order | Every new attempt, also after a product review or a factory change |
| Codex weekly limit | 80 percent | Usage of the ChatGPT account, also outside the Hub |

The token defaults come from measured orders. One full implementation step used 2.7 to
5.7 million tokens. 20 million leave room for planning, reviews and rework. At the
measured mix this is about 20 USD. An unattended night once used 92 million tokens in
one order, its integration and two follow-up orders. The project limit stops that after
40 million. A larger `budget.max_tokens` in an existing configuration raises the
order default to the same value and the project default to twice that value.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    limits:
      order_budget: {max_tokens: 30000000, max_cost: 25, max_restarts: 1}
      daily_budget: {max_tokens: 60000000}
      codex_weekly_percent: 90
```

`max_tokens: null` removes a default token limit. An order start can set its own order
budget and number of restarts. It can only lower the project limit. There is no default
in euros because models without a known price could not be checked.

A reached limit uses the same pause as the other budgets. Raising it applies to this
order and its later attempts. Other orders keep the configured project limit. The Hub
counts an unfinished or successful call without reported usage as 60,000 tokens and
0.06 USD, the average of the measured calls. The usage is stored under `spending/` in
the private runtime. Deleting an order keeps its share of the project limit. Factory
conversations, experiments and standalone Sprowi jobs do not count.

After the last automatic restart, a repeated retry is refused. **Try again** then asks
the owner to allow one more attempt. Each decision allows exactly one.

**An agent must never call `allow_restart` or `extend_budget` for the owner.** The Hub
cannot check this. The browser and local tools share one access, so a program that
deliberately sends the owner decision is accepted. The refused retry names the
rule in its error message, and the Hub stores time and job of the decision.

The Hub reads the Codex weekly limit from the account at most every five minutes. This
costs no model call. If Codex reports no weekly window or cannot be read, the last value
applies until its week ends. Without any value, this limit does not pause.

The tests in `tests/native/smoke.py` check several pauses of the same run,
outdated decisions and completion up to the checked Git result.
`tests/status-browser.cjs` checks the budget fields, saving in the designer and
the approval. `tests/native/test_contracts.py` checks the Git contracts.
`tests/native/test_order_budget.py` checks the limits across attempts and orders.

## Product vision

[From idea to observable experiment](VISION.md) describes the tasks of Sprowi,
Factory Hub and the Startup CLI. To try it out, see
[Research and handoff](docs/sprowi.md#from-research-run-to-order).

### Updates on GitHub

Dependabot checks Docker images, Python, npm and GitHub Actions weekly. Security
updates run independently. [Watch Windmill releases](.github/workflows/windmill-watch.yml)
checks the Git reference in the ADD line of `Windmill.Dockerfile` daily at 05:23
UTC and when started manually on main. For the latest stable version, an issue
appears with a version comparison and release notes. Security advisories that may
apply each get their own issue with the prefix `[Security]`, even without a new
version. Please check unclear version ranges manually. Closed notices are not
created again for the same tag or the same GHSA. The workflow does not update the
runtime automatically.

Local trial run with a signed-in GitHub CLI: `python3 scripts/windmill_watch.py`.

## Brand colors

The website maintains the [color variants and logos](https://github.com/Deploy-your-Startup/deploy-your-startup-website/tree/main/frontend/brand).
Copy the exported file `frontend/public/brand.css` to the Hub as `static/palette.css`.
The Hub loads it locally without accessing the website. To switch in the Hub, set
`data-brand="blue"` or `data-brand="gold"` on the HTML root element in `static/index.html`.
Without the attribute, the exported default applies. The colors of the machines and the
order states are independent of it.

### Images in the automated review

For a selected `checks.*` action with `evidence`, the project can additionally set
`review_images: true` in `factory-interface.yaml`. This permits the before and after
images to be sent to the review station's model provider. Use synthetic data only and
choose a model that supports images. Without this option, the images stay out of the
model requests. The worker checks the evidence against the delivery commit and includes
the PNGs in scene order in every review call. If hashes differ, the check stops.
Approvals and publication stay unchanged.

### Maintenance and recovery

For a project dedicated to small fixes, merge the
[maintenance settings](examples/maintenance/factory.yaml) into its existing feature workflow.
This skips the extra brief confirmation while retaining clarification, plan approval,
verification and review. The Hub never guesses permissions from order text.
The designer shows the draft choices. Visit details show station time, human waiting time
and decisions across the run. An identical answered clarification on the same input
revision stops planning safely. **Try again** keeps the discussion in a new attempt.
After a drafting timeout, an unchanged order with the same base and policy keeps the draft request.
On a generic flow failure the Hub checks the child job for a native timeout and
displays the limit without exposing the command.

### Approvals with Windmill OSS 1.910

The authenticated Hub action validates the decision and checks that the current
module of the nested flow is waiting for the recorded gate job. It uses Windmill's
owner resume endpoint. A separate decision job cannot sign another run's gate.
The UI keeps its scoped token and the flow rechecks the decision and plan revision.
Existing suspended flows keep their graph and can accept answers after the update.

Run `bash scripts/test-gate-resume.sh` with Docker Compose to exercise a synthetic
Git project, a local model fixture and both worker pools in a disposable stack.
The test submits a stale answer, a valid reply and a duplicate through the same
scoped Windmill actions as the Hub and verifies the independent approval pause.

### Docker Compose for local project stations

Start the local Factory through the CLI. A regular build, check or review can run
`docker build`, `docker compose up -d`, `docker compose exec` and
`docker compose down -v` in its checkout. Published ports are reachable from
that worker. Use build contexts, named volumes and `docker cp`. Host bind mounts
resolve inside the private engine and cannot see the worker checkout. Run all
commands that need the same services in one station. A retry or another station
starts with a fresh engine. No Docker service starts until the first CLI call.

Windmill OSS 1.910.0 routes the existing Bash script to `factory-work`.
A single container image annotation cannot orchestrate a Compose project.
The local runner starts a pinned rootless Docker daemon in a privileged outer
container with the worker's network namespace and a private socket directory.
The worker stays unprivileged. The runner never mounts the host Docker socket,
portfolio, checkout or Factory data into the engine. Only use this local
installation for trusted projects. The outer container requires Docker Desktop
to permit privileged containers. Each active engine has a 5 GiB ceiling and a
one-hour lifetime. Budget for concurrent builds. The runner removes the engine
when the station releases its request. Restricted sandbox commands retain their
existing policy and do not receive the engine. Model permissions, review write
rules and publication approvals remain in effect.

Engines share downloads of public images, for example PostgreSQL, through the container
`factory-image-cache`. It starts with the Hub and also serves native sessions. Downloads expire after 14
days. It keeps running when you stop the Hub. To delete it with its data, run
`docker rm -f factory-image-cache` and `docker volume rm factory-cache-images`. The next start of the Hub creates it again.
[Details and limits](docs/adr/0014-native-agent-sessions.md#shared-image-cache)

Run `FACTORY_TEST_ENGINES=1 bash scripts/test-gate-resume.sh` to test a real
Windmill order with a local model fixture and Docker Compose.

### Native Claude Code and Codex sessions

By default an agent station works with the Hub's own `shell` tool. Add a harness to give it a
full session of the CLI that fits its model: file tools, image viewing and applications that stay open
while the agent tests them in a browser. It is off until a project opts in.

```yaml
implement:
  harness: {type: auto}      # auto, claude-code or codex
  runner: {memory_mb: 4096}  # optional, 1024 to 16384
```

Choose the model and thinking level as usual. Claude Code needs a Claude or Anthropic access, Codex a
ChatGPT or OpenAI access. The designer shows the session under **Task & model** and the order
shows its messages, commands and viewed images live.

Each visit gets a new container from the worker image. It holds the checkout and one login, and it
has no Factory data and no access to the Docker socket of the host. Chromium and Playwright are ready for the agent's own checks. The project
installs its other dependencies there, including a browser version its tests pin. Downloads stay in a
Docker volume `factory-cache-…` per project, which you can delete at any time. Remove `tools`, `tool_policy`
and an active `sandbox` from the station first. Plan memory for parallel orders: each session may use
its full `memory_mb`. A custom `runner.image` must extend the worker image and be available locally.

The agent can start the project's Docker Compose stack and use the application in its browser. The first
`docker` command starts a private engine for this visit, with bind mounts from the checkout and published ports
on `localhost`. It may use up to 5 GiB in addition to `memory_mb`. Give Docker Desktop enough memory. Containers, images
and data end with the visit. [Details and limits](docs/adr/0014-native-agent-sessions.md#docker-compose-in-a-session)

Check the terms of your model access before you run a subscription unattended. See
[ADR 0014 · Native agent sessions](docs/adr/0014-native-agent-sessions.md) for limits and reasons.

Run `FACTORY_TEST_SESSIONS=1 bash scripts/test-gate-resume.sh` for a Windmill order with both real CLIs
and a scripted model. No account is used.

### Run diagnostics

Open **Run diagnostics** above the order, then expand a station visit. Each visit keeps
its own queue time, elapsed time, outcome and saved limits. The timeline orders model
requests and recorded tool calls by their start time relative to that visit. Compare
the failure reason with the last result and Git revisions. A non-zero exit can be
expected, for example when a search has no matches.

Model time includes provider setup and response handling. A retry can add requests
within one turn. Token coverage counts requests with reported usage. Missing reports
contribute no estimate. The pricing breakdown below the timeline includes cached
input and reasoning where available. Fresh sessions count successful requests through
the ephemeral Codex and Claude Code adapters with the new instrumentation.

Older session snapshots can show more requests than results and have no tool durations.
Only finished tool actions have timings. Protected tools omit names and exit codes.
A canceled visit can have incomplete measurements. Queue, human waits, setup and
verification can account for time outside of model and tool calls.

### Reuse a station operation

Give each station a unique ID in `factory.yaml`. Choose its operation with
`uses` and connect outcomes with `on`. The ID grants no permissions. In this
example the owner first accepts the scope and later signs off on the checked
guide. Each writer and reviewer has separate instructions.

```yaml
version: 1
workflows:
  feature:
    start: scope
    limits: {rework: 3}
    publish: {mode: local, automatic: false, draft: true, target: main}
    stations:
      scope:
        uses: approval
        on: {approve: draft, reject: stop}
      draft:
        uses: edit
        instructions: Write the guide.
        on: {pass: examples, failed: stop}
      examples:
        uses: edit
        instructions: Add examples to the guide.
        on: {pass: links, failed: stop}
      links:
        uses: verify
        checks: [checks.docs]
        on: {pass: accuracy, failed: draft}
      accuracy:
        uses: review
        instructions: Check each command against the implementation.
        on: {pass: readability, revise: draft, failed: stop}
      readability:
        uses: review
        instructions: Check whether a beginner can follow the guide.
        retry_limits: {revise: 1}
        on: {pass: signoff, revise: draft, failed: stop}
      signoff:
        uses: approval
        on: {approve: ship, revise: draft, reject: stop}
      ship:
        uses: deliver
        on: {pass: complete, failed: stop}
```

For a project with an npm script called `check:docs`, register the command in
`factory-interface.yaml`. Changing the command leaves the line intact.

```yaml
version: 1
actions:
  checks.docs: {argv: [npm, run, check:docs]}
```

The readability review can send the guide back once. All returns share the
workflow's rework allowance. Every new draft passes through both reviews again.
A limit of zero stops on that outcome. Omitting `retry_limits` keeps the
workflow allowance. Only return routes accept a limit.

| Operation | What the station does |
| --- | --- |
| `agent` | Inspect the workspace and return a summary or typed outputs. |
| `edit` | Change the working tree. |
| `action` | Run a fixed project command selected by `action: scripts.<name>`. This does not certify delivery. |
| `relay` | Forward matching typed inputs from the previous station as outputs. |
| `approval` | Pause for a decision specific to this visit. A previous answer cannot approve a new visit. |
| `check`, `verify` | Run declared `checks`. The last `verify` on the successful path records the delivery receipt. |
| `review` | Review the verified revision. |
| `feedback` | Relay repair feedback. |
| `plan`, `review_plan`, `approve_plan` | Create, review and authorize the run's plan. A general approval cannot authorize a plan. |
| `deliver`, `author_pr` | Finish delivery or have an agent write the pull request text for PR publication. |

To split verification, point `links.on.pass` to another `uses: verify` station
with its own checks and route its success to `accuracy`. All suites must pass
on the same revision. Keep edits before the first suite and route repairs
back through the suites. The compact integration workflow cannot skip human
decisions, so use the explicit line for projects with approval stations.

Each run can own one optional plan, one plan authorization, one final receipt
and one delivery. Existing stations with `kind` and `role` still work. Choose
one syntax per station. An invalid project cannot start until corrected.
Other projects remain available.
