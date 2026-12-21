# Portfolio in the Factory Hub

The import takes over every project from `projects.yaml → projects` as a factory
with a **portfolio line**. If exactly one existing factory is connected to a
project of the same name, it appears on the board only once. With research
activated, its overview shows the **standard line** and **idea development**
together. **Review order** opens the previous portfolio line for the plan review.
With research deactivated, the plan check stays visible directly as a line. If the
assignment is ambiguous, the factories stay separate.

| Component | Source and task |
|---|---|
| Portfolio | The **idea workshop** shows proposals from `ideas/NNN-*.md`. **View idea line** opens the portfolio's `discovery` process. |
| Idea | An idea can be input for a startup, the seed of a new startup or still open. The optional Markdown section `## Target` states the registered project name or `new-startup`. The earlier heading `## Ziel` is still read. Proposals without an assignment stay in the portfolio. An owner decides on the selection. |
| Portfolio line | The factory shows `workflows.feature` from the respective startup's `factory.yaml`. Without its own file, the portfolio default applies. Conditions and transitions are under `on`. |
| Startup interface | `factory-interface.yaml` binds named actions to commands and resources to files in the startup repository. The preflight reads them from the pinned Git commit. Project metadata of an existing `startup.yaml` can stay there. |
| Execution | Windmill runs the intake station and hands a successful order at the output to `sprowi.plan-review` over to the local Sprowi worker. A job records the commit, playbook and order hash and the next station. |
| Further stations | The design provides for Sprowi for idea proposals, planning, implementation and review. Project code and checks are to run in separate, short-lived sandboxes. The plan review runs in a Sprowi sandbox. Implementation and publication after approval are still open for this import path. |

## Try it locally

Start the Factory Hub with `python3 scripts/start-compose.py`. The following commands run in the runner repository with `requirements.txt` installed. `HUB` denotes the local portfolio checkout with `projects.yaml`, `ideas/` and `projects/startups/<name>/`.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" import
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" run \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF"
```

The default is `$HUB/factory.yaml` in the format of the [template proposal](https://github.com/Deploy-your-Startup/startup-factory-template/pull/66). If the playbook is still in a separate template checkout, give the option `--playbook /path/to/factory.yaml` before `import` or `run`. For a separate startup checkout, `run --repo /path/to/worktree` can be used. The import shows the local draft; the run reads the startup's production line and interface from `--ref`. Private project data, result files and tokens belong in the ignored Compose data directory.

## Navigate in the Factory Hub

All factories stand independently of each other on one board. Importing again takes
over changes to the project registry, the ideas and the portfolio lines.

- Drag a factory to its new place. Escape cancels dragging. The layout is saved in
  this browser under the same address. Orders and production lines stay unchanged.
- Drag the free area, or hold the space bar while dragging, to move the view. The
  mouse wheel zooms towards the pointer. On a touchscreen you can spread two fingers.
  When you zoom in, up to three station names appear per factory.
- **Fit all** shows all factories and clears the search and status filters. **Reset
  layout** restores the original places. You can undo this action immediately.
- In **Find factory**, Enter focuses the first match. Press it again to open it.
  **List** also shows long names and orders. On the board, the arrow keys move the
  view and Shift + arrow keys move the focused factory. Use + and − to zoom and 0 to
  fit all factories.

### A factory's production lines and runs

If there are several runs, clicking the factory opens its overview. This also applies
to the list and to **View runs** at Sprowi. With a single current run you go straight
to the order or report. If both lines are available, the line selection opens before
the first run. Sprowi offers **View production lines** for this. In the designer, in
the order and on the portfolio line, **Go to factory** leads to the overview. **All
factories** takes you back to the Factory Hub.

For each available production line you see the number of stations and open runs.
**Standard line** opens the [designer](station-contracts.md), **New order** the
corresponding form. **Idea development** shows this startup's research runs. **Review
order** opens the imported feature playbook. Select a station and open **Line
details** to see its possible transitions.

| Group | Which runs appear here? |
| --- | --- |
| **Your turn** | Open questions and pending approvals |
| **In progress** | Running orders and jobs in the queue |
| **History** | Results, stopped runs and earlier attempts |

If an order on the standard line has several attempts, only the latest counts as open.
Every attempt stays individually accessible. A portfolio run that exists both in the
history and as the current run appears once. If the factory has both lines, each entry
names the corresponding line. A factory with an open question and an order running in
parallel can be found under **Your turn** and under **Working**.

### Addresses and browser navigation

The parameter names are kept from earlier versions so that saved links keep working.

| Target | Address |
| --- | --- |
| Factory with a standard line | `?fabrik=<ID>&view=runs` |
| Factory with only a portfolio line | `?fabrik=<project name>&linie=portfolio&view=runs` |
| Designer of the standard line | `?fabrik=<ID>&view=design` |
| Idea development in the startup | `?fabrik=<project name>&linie=ideen` |
| Portfolio line | `?fabrik=<project name>&linie=portfolio` |
| Run of the standard line | `?run=<run ID>` |
| Report of the portfolio line | `?lauf=<job ID>` |

Copy the address from the browser to open the target again after signing in. Older
bookmarks are rewritten when opened. If you open a run from the factory overview,
**Back** first leads to the selected entry and, at the next step, to the previous board
view with search, filter and focus. Zooming creates no additional history entries.

## Scope of the portfolio line

The intake must be `feature.prepare` with a `ready` and a `failed` output. A real Windmill worker checks the order, interface version, existing test policy and declared checks. The native branch chooses the target given in the playbook. The CLI exit code is 0 for a successful preflight and 2 for findings. The files under `.local/compose/portfolio-runs/` contain the result for each job. The portfolio line shows the last preflight for a matching playbook.

In the Kartenalbum comparison, the interface was missing at the base commit of PR #99. The first job took the output to `stop`. A local test commit on the same base added the test policy and three existing mise checks. With the same order and playbook, the second job reached the output to `plan-review`. This earlier CLI comparison ended at the handoff. On the portfolio line, Windmill now also runs the model review and records the transition to the next station. Open decisions for Justin and Philipp are the model and budget binding per station and the handoff of sandbox evidence to Windmill.

## Checks

```sh
.venv/bin/python -m pytest -q
node tests/board-browser.cjs
node tests/factory-runs-browser.cjs
node tests/native/portfolio-browser.cjs
```

The board test checks placement, zoom, search, list and history with 10 and 50
factories. The second browser test covers parallel orders, earlier attempts and the
selection with linked production lines. The last test expects a running local Factory
Hub with an imported portfolio. It opens the idea list, the idea line and the imported
factories through the signed-in interface. `tests/status-browser.cjs` and
`tests/registry-browser.cjs` check live status, reports and project switching with
controlled data.

## Start an order on the portfolio line

Start the Hub with `scripts/start-compose.py --portfolio "$HUB"`. The local Sprowi
worker then also accepts direct orders through the Hub's Windmill access. An older
worker that is already running must be restarted after its jobs have finished. When
starting the worker manually, `--line-orders` enables this function. Give access to
trusted people only. Starts can incur model costs.

- **Portfolio line → New order** opens the title and description. With **Start
  order**, the line checks the last commit in the clean local checkout of the
  registered project. The imported playbook must match. Depending on the transition,
  the plan review follows. Switch to the standard line for the implementation.
- **View idea line → New order** starts new research after **Start order**. Project
  focus and research request are optional. Sprowi researches with the configured
  sources, assesses the proposals and records checked ideas under `ideas/` in a local
  Git commit. **View ideas** opens the idea workshop. Browser orders push no ideas,
  even if CLI publication is activated.

### Alternatively, prepare an order with the CLI

Place an order with its Git revision in the local Factory Hub.

```sh
.venv/bin/python scripts/portfolio-pilot.py --hub "$HUB" stage \
  --project "$STARTUP" --ref "$REVISION" --brief "$BRIEF" --title "$TITLE"
```

Open the **portfolio line**. It shows the prepared order. Under **Line details** you
find the commit and, after the start, the job ID. **Start run** starts the Windmill
job at the playbook's intake station. The portfolio line shows the transition reached
or, if the Sprowi adapter is missing, the blocked plan review. A selected AI station
shows the engine and model from the imported playbook. A running job stays visible when
closed and reopened. A changed playbook requires the order to be prepared again.

For a clearly linked factory, **New order on the standard line** opens the form for a
separate order. You need a connected model provider to start it. Under **Line
details**, **Design standard line** opens the designer.

### Connect Sprowi for the plan review

Connect the local portfolio checkout to Sprowi at the start. It needs Docker Sandboxes,
the configured model account and, for every startup, a clean checkout under
`projects/startups/<name>` at the prepared commit. The production line and the order
come from the selected startup. The connection applies to all imported factories.

```sh
python3 scripts/start-compose.py --portfolio "$HUB"
```

The start saves the selection privately under `.local/`. For an installation with a different model account, `--review-engine` and `--review-model` can be set at the start. The credentials stay on the host. See [migration](sprowi.md). The host worker stays active during a running review.

**Start run** creates a Windmill flow. After the intake check, it requests exactly the plan review. Sprowi reads the pinned order and uses its agent sandbox. Windmill waits for the verdict, follows the output named in the playbook and saves the result under the same job ID. If the connection is missing or the verdict is invalid, the owner sees the error in the run.

**View current run** opens the evaluation. The link also works after a reload. **Recent runs** contains up to ten entries per project. The evaluation shows the model actually used, the review duration, open points and available token measurements. For Codex, cache reads are included in the input tokens. The total counts input and output once each. Missing measurements appear as “Not reported”.

An active Windmill run lights the factory and moves its conveyor belt. When work is handed to a human, the factory shows “Approval needed”. Open an executed station in the report. Under **In** you read its input data, under **Out** its saved result. The report takes over the data of the Windmill jobs. For older runs without retrievable station data, the saved summary stays visible.

### Local direct access

For a personal test on your own computer, the UI container can use the restricted access key for the interface. To do so, bind the UI to `127.0.0.1:8787`, mount the file with the UI key read-only and readable for the process, and set `FACTORY_LOCAL_UI_KEY_FILE` to this container path. The browser then opens the Factory Hub directly. This access applies to local browsers on this computer. The setting and the key file belong to the private installation. If you remove the setting and recreate the UI container, the sign-in appears again.

### Registration during onboarding

The installer can connect an existing portfolio to this installation. For every
startup, the app takes the GitHub address from `projects.yaml`, clones the repository
and links it to a factory in the sidebar. Onboarding again uses existing connections.
If names or addresses conflict, the app asks for clarification.

When setting up GitHub access, select the respective owner's affected repositories in
the browser. For automatic pull requests, grant **Contents** and **Pull requests**
read and write access. For CI checks, grant **Actions** read-only access.
The terminal hides the token during entry and the Hub saves it as a Windmill secret.
If you supply `FACTORY_GITHUB_TOKEN` or reuse a saved token, check those permissions
in GitHub. Onboarding only prefills permissions for new tokens. The model selection opens in the interface on first
start. It includes Claude with an Anthropic API key, OpenAI, OpenRouter, Ollama and
your own compatible endpoints. For a ChatGPT subscription, you sign in with the Codex
client's device code.

The acceptance criteria for connected startups are in [ADR 0001](adr/0001-portfolio-onboarding.md). For local tests, `scripts/onboard-portfolio.py` supports the options `--local-checkouts` and `--port`.
