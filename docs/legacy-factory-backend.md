> Historical documentation from before the Windmill migration. For operation and architecture, the current [README](../README.md) applies. Button and page names are given in English here; the interface at that time was in German.

# Startup Factory MVP

A usable Factory with the original factory artwork. Connect a repository, add a model provider, describe a feature, approve the reviewed plan, follow results and rework, and push the result branch.

## Home: your factory campus

The Home view uses the same factory campus artwork as the end of [deploy-your-startup.com/ai-factory](https://deploy-your-startup.com/ai-factory/). Every existing Factory appears as a clickable factory with its name and current order status. Open human decisions take precedence over running work; for each order, the latest attempt counts. Free plots are dimmed and open “New Factory”. No sample startups or invented runs are created.

Clicking a factory zooms to its plot and opens the current run shown. If there is no order yet, this Factory's configuration opens. The configuration stays accessible through the gear in the drawer and the factory sign in the run. **← Home · All Factories**, **Home** in the drawer or the wordmark lead back. Without a saved view, the application starts on Home; the last view chosen is kept within the browser session. On small screens the campus can be moved sideways. The plots are accessible by keyboard; with reduced motion there is no zoom.

## This local instance

The application runs on port **8787**. `python3 scripts/open-local.py` opens the personal access link. Alternatively, paste the content of `.local/ui-token` into the sign-in field. The browser stores the key only for its session.

In a Docker sandbox, the port must be published on the host:

```sh
sbx ports codex-private --publish 8787:8787/tcp
```

GeldSpur is stored as a local repository suggestion. Every run takes over only a Git commit; unsaved working files are not taken over. The existing checkout stays untouched.

## Factory interface and alignment with the shared concept

The interface uses the hall and rocket renderer of the published AI Factory page, connected to the real Windmill runs. The left drawer contains the Factories and their orders. In the production line, the ten stations are next to the hall; the read-only YAML view is next to or below it, depending on the available width. General model access and integrations are available through “Configuration” at the bottom of the drawer. The original artwork is kept as a separate reference view.

The start page concentrates on order, status and factory. Repository and check commands are accessible through the repository dialog in the respective Factory's edit view. Clicking a station opens its processes. Under “View process”, individual station visits can be selected, including earlier visits of a rework loop. Input commit, output commit, station result, duration and job output belong to the selected visit. Files and the total diff remain views of the complete run. For existing runs, model and YAML are shown from their saved configuration; cost and tokens explicitly read “Not recorded”.

The [comparison with Philipp's website and PRs](comparison-philipp.md) describes similarities, differences and a shared target architecture. The PoC does not yet adopt the `uses`/`factory-interface.yaml` schema, cost budgets, trial series or the T3/Kubernetes operation from the concepts. There are no controls without function for these possibilities.

## Factories, orders and monitoring

The sidebar icon at the top left opens the drawer. While the sidebar is open, it disappears from the header; the sidebar is closed with the icon inside it. On wide screens it can stay visible next to the hall; on small screens it opens as dismissible navigation with Escape support.

- **Select a Factory:** the entire Factory button with the gear opens the large edit view with the familiar hall. Its orders appear below it in the drawer. Clicking an order opens its saved process. An order describes a goal; another attempt through the Factory coach stays assigned to the same order. Orders already created separately are not merged afterwards. Earlier attempts stay individually accessible. Order rows are compact; long titles are shortened and shown in full as a tooltip. Each Factory's order list can be collapsed. Open attempt lists stay open when switching attempts and during status updates, including on small screens; the expanded state is kept in the browser session.
- **Chats:** the selected Factory's saved consultations are next to the orders in the drawer. Title, process, time and result status help to find them again. A click opens exactly that history with the answer and proposal; new messages continue it. Older process consultations are found too. The trash icon on the chat permanently deletes a history after confirmation. This also removes unused proposals; orders, runs and Factory changes already applied are kept. While the agent is working in this browser, deletion is blocked. Conversations are stored on the server, not only in the browser; input drafts not yet sent are kept separately per chat while the browser page is open.
- **New order:** accessible in the drawer and through “Start a new order” in the Factory configuration; opens the input for the selected Factory. Switching between Factories keeps their input drafts within the browser page.
- **Try again:** for a stopped or completed attempt, manually restart the same order without a consultation or a new order. The new attempt takes over the request and settled answers, uses the current Factory/model configuration and the current revision of the base branch and starts again at planning. Earlier code changes stay in the old attempt; they are not taken over as the new base. The counters start at zero, and the same automatic limits and a new plan approval still apply. Multiple clicks and repeated requests after a restart open the same successor attempt. An older attempt shows “Open current attempt”. Active jobs must first be ended; a changed repository assignment prevents accidental repetition on a different repository.
- **New Factory:** give it a name, select an existing repository or connect one later. Every Factory gets its own copy of the ten-station line without additional project-specific write permissions. The MVP still supports the fixed job types and transitions.
- **Adapt a Factory:** through the Factory button in the drawer. The angled hall first uses the full width. The chat input with model selection is directly at the bottom left of the canvas. On sending, the view changes with an animation to the chat on the left and a top view of the factory floor on the right. The same machines, stations and transitions are kept; the main line runs in three connected production columns, with rework and stop in a separate area below. “Factory overview” returns to the angled hall, “Open conversation” opens the chat without sending a message. The view is remembered per Factory in the browser session. On small screens, the chat and factory floor are below each other; with reduced motion the change happens without animation.
  - Checked proposals that have not yet been applied appear directly in the artwork: changed stations in green, shared changes on the green “Factory properties” button at the top right. A click opens properties and before/after values and sets the process context for the chat. Shared limits and write permissions can also be viewed in the station properties. Invalid or outdated proposals are not shown as a valid green preview. After applying, the hall shows the saved revision without open change markers.
  - “Factory properties” at the top right opens the shared settings. The previous two entry points in the canvas are removed; the chat input “What would you like to change?” also works without an existing order. It extends over the full width, with a send arrow directly in the field. Enter sends, Shift+Enter inserts a line break. The models of all connected providers, grouped by access, can be selected at the field. The selection is remembered per conversation and used only for the Factory chat; the model configuration of new orders stays unchanged. New agent answers show the model used. “Refresh model list” loads the catalog again; if a catalog is unavailable, the connected default model stays available. If access has changed in the meantime, it must be reloaded before the next message is sent.
  - Processes are selected directly in the artwork; there is no additional station bar. Describe requests in natural language; the preview shows checked before/after changes and a colored `factory.yaml` diff. Names, assignment to repositories already connected, process instructions, limits and write permissions can be changed this way. Only “Apply changes” saves. The conversation then continues with the current revision. “More options → Edit YAML yourself” remains an optional expert view. Applying and consulting affect only new attempts of the Factory concerned. Existing attempts keep their repository, model and configuration. Model access is managed jointly in the workspace. Every AI process can use its own access and model; the interface offers a single model selection for this.
- **Configuration:** Windmill status and access to the general configuration are at the very bottom of the drawer. Several model providers can be connected and edited here, and a default chosen. Existing model access is taken over automatically. Under Integrations, Slack bot access can be checked and saved; messages and Slack questions are not yet activated.
- **Model per AI process:** click a station in the Factory artwork, select a model and save. The single selection list groups models by connected access. “Use default” uses the workspace default. Script and human stations have no model selection. The selection is saved in the Factory configuration; when an attempt starts, models and access are frozen per station. Changes apply to new orders and new attempts, not retroactively to running ones. If a chat proposal is open, it must first be applied or a new conversation started.
- **Monitoring:** select all Factories or a single one. The figures are number of orders/attempts, results, active/waiting/stopped attempts, success rate, average time to result, human interventions and human waiting time. The process table shows duration, measurement coverage, visits, errors, rework and queue time.

The time to result runs from the start of a successful attempt to the finished result branch and includes queues and human waiting times. Process duration measures the pure execution of a completed station visit. The success rate is successful / (successful + stopped attempts); open attempts do not count towards the denominator. Human interventions count accepted answers, approvals and change requests; inherited answers from earlier attempts do not count again. The approval is not an automatic job and has no execution time of its own in the process table.

Missing historical measurements appear as “No measurement” or “—”. **n** shows the sample that can actually be evaluated. Historical human interventions are evaluated only with sufficient saved evidence; human waiting time is recorded only for new attempts from this version on. There are no estimated costs, tokens or fictional success values.

Factories are stored in `.local/factory.sqlite`. The one-off migration assigns existing projects to a Factory without rewriting saved runs. Authenticated APIs: `POST /api/factories`, `POST /api/factories/{id}`, `GET /api/monitoring?factory_id=…`, `GET/POST /api/factory/config?factory_id=…`, `GET /api/factory.yaml?factory_id=…`. New orders use `POST /api/runs` with `factory_id` and `task`. `POST /api/runs/{run_id}/retry` creates a manual successor attempt within the same order or returns the newer attempt that already exists. It does not change the original run and bypasses no approval. The previous `project_id` can be used only if the Factory assignment is unambiguous. The global YAML API without a Factory ID is kept as template access for older clients; the interface always uses the selected Factory.

## Repository and run knowledge in the Factory chat

With `inspect_factory`, the Factory coach can research the connected Git repository itself: filter file names, search text, read files and refresh the configured base branch. Every research step names the commit used. Historical run revisions are selected explicitly by run ID and stay unchanged. The agent can page through all orders and attempts **of the selected Factory** and read frozen configurations, human answers, station results, logs, recorded agent conversations and file changes. It must research existing information before asking the operator for paths or excerpts. Sources used appear in an expandable section below its answer.

“View repository” in the Factory configuration opens the same read access for humans: search in file names or contents, text view with line numbers, further pages and selection of an earlier run revision. “Refresh source revision” fetches the configured branch into the local mirror. Without a refresh, the last saved source revision is shown. Files from unsaved local changes are not taken over.

This research has no shell, write, approval or job tools. Credential files, private keys, binary files and symlink targets are not read; known access and job keys are hidden in output. Text files are limited to 1 MB and results are delivered in pages. One answer can use up to 40 read calls in at most 16 model rounds. Readable files under `deployment/` are available; the existing write rules are independent of this. Changes to the Factory are still shown as a proposal and saved only with “Apply changes”.

## Operation

1. **Select Factory → This Factory's repository** opens a separate dialog. The Git field stays unchanged when emptied, during status queries and when reopened. “Use GeldSpur locally” takes over the local suggestion only on click. **Connect repository:** Git HTTPS address or local checkout, desired branch, Git token if needed. Check commands are detected from `mise.toml`, `package.json` or pytest configuration. Under the advanced settings they can be replaced and permitted change areas defined.
2. **Configuration → Connect provider** opens a separate dialog. Further access is added to the existing access; “Use as default” selects the default for new AI processes. Under “In your environment”, API access from environment variables, usable Codex model configurations and a local Ollama instance are detected. The model selection is loaded automatically for detected access. For Codex it comes from the catalog of the existing connection; internal models hidden by the provider do not appear in the selection. A previously selected model stays selected when reopened. “Use” checks the selected model and takes it over only after success; a failed switch keeps the previous connection. For OpenAI, **Continue with ChatGPT** opens the official browser sign-in without an API key (see below). For other API access, expand “API key or other providers”, select a provider, paste the key, choose “Load models” and select a model. API address and format are prefilled and can be changed under the advanced settings. “Connect & check” keeps the previous access if there are errors. CLI installations without a usable API connection are shown, but pure ChatGPT/Claude Code subscriptions are not taken over as API keys.
3. Enter a feature. The specification and plan review run automatically. If a product decision is open, **HUMAN needed** shows the specific question at the top of the page. The human icon marks the station that triggered it. **Answer question** opens the context, history and answer field; suggested answers only fill the draft. Only **Send answer** continues the planning.
4. Open the plan at the station **Approval → HUMAN needed** or with **Review plan**. **Approve plan** and **Revise** are directly in this dialog. The approval stays bound to the plan revision saved when it was opened; a plan changed in the meantime is not approved by mistake.
5. Follow the implementation, deterministic checks, review and limited rework. Every station shows its result, its commit and the job output.
6. At the station **Result branch**, **Push branch to the repository** publishes only the unique `factory/<run-id>` branch. There is no automatic merge or deployment. For a local repository, only a new branch is created; its working directory stays untouched.

## Connect OpenAI in the browser

Under **Configuration → Connect provider → Continue with ChatGPT**, the Factory prepares a one-time device code and tries to copy it to the clipboard. “Copied to clipboard” appears only on success. The code stays visible below with a copy icon; if clipboard access is blocked, it can be copied manually. Only **Continue to OpenAI** opens the official sign-in page in a new window. Paste the code there, sign in with ChatGPT and confirm. The Factory then detects the login automatically. Return to the Factory, select an available model and click **Connect & check**. The check generates a short model response and uses the quota of the connected plan. The provider is saved only after a successful check. The previous default provider is kept; the new access can be selected as the default or specifically per AI process.

Device code sign-in must be enabled in the ChatGPT security settings or by the workspace admin. The sign-in link needs no callback to the Factory and therefore also works with port forwarding or a protected HTTPS instance. The code and **Continue to OpenAI** stay available in the dialog during the sign-in. Reloading or reopening the dialog does not overwrite the clipboard.

The Factory needs the official Codex CLI on its server (`codex --version`). The Docker image installs the tested version `0.167.0`; for local operation, `codex` must be in the Factory process's search path. Sign-in, token storage, renewal, model catalog and model calls run through `codex app-server` (stdio). The Factory no longer has its own OAuth client registration and does not take over subscription tokens as API keys. The API connections for other providers are kept.

**Edit access** loads the model selection; **Sign in with ChatGPT again** starts a new login. Every sign-in attempt uses its own `CODEX_HOME` under `.local/codex/<id>/` (directories `0700`). Account metadata is under `.local/oauth/openai/` (files `0600`). These directories contain private credentials and do not belong in archives that are passed on. The browser receives only the one-time device code, status and account information, no access tokens. The Factory reads tokens only for the existing output masking; Codex manages their use. Global Codex configuration and OpenAI API environment variables are not taken over for this connection.

Cancellation, a wrong account or a failed model check replace no saved access. When signing in again, the old access is kept for run configurations already saved; new configurations use the new access after a successful check. Accounts already connected through the earlier direct OAuth method must sign in again once. An open attempt is shown again when the dialog is reopened or the page reloaded. After 15 minutes at the latest, earlier expiry at OpenAI or a server restart, the sign-in must be started again.

For each model request, the Factory passes the conversation state to a short-lived Codex thread. Only the declared Factory tools are offered as dynamic tools; environment access and shell tools are disabled. Tool requests go back to the Factory's existing execution process with its approvals. Results flow into the next conversation state. Unexpected tool or approval requests are rejected.

**Claude:** The existing Anthropic connection remains an API connection. Integration of Claude Code is not part of this sign-in.

`tests/test_browser_login.py` checks the HTTP process, process communication, account separation, signing in again, errors and model/tool calls with a strict Codex process fixture. `tests/login-browser.cjs` checks the code display, pop-up and fallback, resumption, model selection and small screen sizes. A complete real account sign-in requires confirmation by the user at OpenAI.

Sources: [Codex sign-in](https://developers.openai.com/codex/auth/), [Codex App Server including device code sign-in](https://developers.openai.com/codex/app-server/).

## Scripts in the process properties

For **Check patch & tests**, the connected repository's actual check commands are at the top of the properties. Every entry is executed in its own shell in `/repo`. Working directory, container image and time limit per command are visible. A proposed change of the repository assignment shows the commands concerned in the before/after comparison. Without configured checks, it is stated explicitly that no tests are checked.

**View runner script** opens the Python code currently included through `FACTORY_RUNNER_SCRIPT` (by default `app/step.py`, in the container `/opt/factory/step.py`). This is a read-only view of the current execution, not a historical source code snapshot of an earlier run. Internal script steps such as result, stop and feedback show their purpose and the same script access. Model and agent instructions are shown only for AI processes.

## Read the plan and comment inline

**Open plan**, **Open tasks** and **Open scenarios** show formatted Markdown. Select a passage with the mouse or keyboard: the comment field opens directly at the passage and receives focus automatically. **Enter** saves the annotation, **Shift+Enter** inserts a new line; **Save annotation** stays available as a button. Saved annotations can be edited and deleted through the highlight or the comment list. Comments from the three documents are collected together. They are kept as a draft in this browser session, even after reopening; they are not yet transferred to the Factory. A changed document revision takes over no highlights from the old text.

If a human plan approval is open, **Send for revision** sends the collected passages, file paths and comments back to planning through the existing review action. This is not an implementation approval. The server still checks the saved plan digest; on rejection, the comments are kept. The read-only process view allows drafts but no sending to the pipeline.

The locally included library [Recogito Text Annotator](https://github.com/recogito/text-annotator) handles text selection and highlights, `marked` the Markdown and `DOMPurify` its sanitization. No external service is used. Plannotator's UI is tied to its React/workspace packages; the existing interface is kept here. Dependencies and licenses are under `static/vendor/reader/`. Only to rebuild the libraries: `npm ci --ignore-scripts && npm run build:reader`; the normal start uses the files supplied.

## Questions, process history and editing

The list and factory use the same status information: green = working, orange = human needed, red = finding/error/stop, muted green = done. Every station also carries a readable status. A finding alone is not a request to the human: during automatic rework it explicitly says “no answer needed”. For a stopped run, the order overview shows the reason for stopping, the last finding still open and the preparation needed for a new attempt. The process menu and process view, by contrast, show the status and finding of the selected station or visit. An approval not yet reached is called “Not visited yet”; it takes over no error message from the plan review. A stopped run waits for no chat answer; the display changes neither write permissions nor the run state.

Clicking a station opens its actions:

- **HUMAN needed** comes first if an answer or plan approval is pending. Questions show the actual wording, context, available answers and references to the plan, tasks and scenarios. The visible agent messages and tool calls are below. Answers are assigned to the respective visit; a question that has been superseded cannot be answered by mistake.
- **View process** opens the same history read-only, without an answer or approval field. Visit selection, result and commit revisions as well as files, total diff and job output are accessible here. For an active run, the process menu also offers **Stop run**; at the completed result station, pushing the branch is available. From this version on, visible agent messages and tool calls are recorded locally. Older visits show their saved results and job output with a corresponding note; a missing chat is not invented afterwards.
- **Adjust with the agent**, in the process menu and directly in the process view, opens the Factory coach with the order, latest results, plan and applicable write rules. It uses the connected model provider and creates checked YAML proposals. The explanation, change diff and additional write paths are visible before applying. The coach executes no shell commands and implements no feature.
- **Changes in the chat:** the selected process is kept as context. Editable are the name, station labels, additional `instructions` for AI stations and execution limits as well as `project_access` for narrowly limited write paths per project. The ten stations, job types and transitions stay fixed in the PoC. Invalid changes are rejected with an explanation; the draft is kept. Changes apply only to new runs. Existing runs keep using their saved configuration.

Necessary product questions can arise as early as the specification; the Factory invents no decision in order to ask only at the plan review. The interface assigns the question to its actual station, even if the feedback step is running internally. From now on, questions use up no plan revision round. The plan approval remains a separate decision before the implementation.

For old questions without their own context field, the interface shows the matching section from the plan saved at the time where possible. New agent output should supply question, reason and short answer options separately. Answer drafts are kept during running status updates and when closing and reopening the chat (until the page is reloaded).

The visible session histories are under `.local/jobs/<step-id>/session.json`, outside the repository. System instructions and private model reasoning are not recorded; known Factory, job, model and Git access keys are hidden. Tool output can still contain source code and project data and, like the other local run data, does not belong in public archives.

The coach saves the dialog and the latest proposal under `.local/coaching/`. When reopened, the last consultation for the run and station is loaded. **Apply changes** saves the checked configuration and, where applicable, Factory name/repository assignment together. Outdated proposals are also rejected if Factory metadata has changed in the meantime. The readable preview is calculated from the actual configuration differences. Planning documents of existing orders are context and are not overwritten by the configuration coach. An outdated proposal is rejected if someone has changed the Factory in the meantime. **Plan again with this Factory** separately starts a new run with the previous order and the settled user answers; the new run needs the plan approval again. The original run is not changed. Repeated clicks create no second new attempt.

Additional write permissions are project-specific:

```yaml
project_access:
  "<project ID from the Factory>":
    write_paths:
      - deployment/keycloak-theme/geldspur/**
```

The example must contain the actual project ID. Permissions apply in addition to the previous project paths and are saved with every new run. For `deployment/`, only specific files or subtrees with at least three path components are allowed; `deployment/**`, path traversal and changes to `.git`, `.github` or `.factory` are excluded. The rule is both given to the agent and enforced when files are taken over. Other projects and existing runs do not receive the permission. Repository rules still apply; write permissions allow neither deployment nor access to credentials. The earlier general `deployment/` block stays effective without an explicit exception.

Authenticated endpoints: `GET /api/steps/{step_id}/session`, `GET /api/factory/config` and `POST /api/factory/config` with `content` and `revision`. Chat models: `GET /api/factory/coach-models` returns the catalog, the default model and an opaque identifier of the connected access. Consultation: `POST /api/factory/coach` with `message`, optionally `model`, `provider_id`, `session_id` and either `factory_id` for the entire Factory or `run_id` and `stage` for one process. An optional `run_id` supplies additional order context for the Factory chat; that it belongs to the Factory is checked. `GET /api/factory/coach?factory_id=…` loads the last Factory conversation; `GET /api/factory/coach?run_id=…&stage=…` loads the last dialog. Applying: `POST /api/factory/coach/{session_id}/apply` with `proposal_id`; new attempt: `POST /api/factory/coach/{session_id}/retry`. Outdated configuration revisions are rejected with HTTP 409. Answers use `POST /api/runs/{run_id}/decision` with `action: reply`, `feedback` and the displayed `question_id`.

## Processes

`factory.yaml` contains exactly the ten stations of the artwork:

- Specify feature → Plan review → Approval → Implement → Check patch & tests → Review → Result branch.
- Plan findings lead back to the specification, as do human change requests.
- Check or review findings lead through rework back to the implementation, at most three times.
- Rejection, errors or a manual stop lead to Stop in the thread and Feedback in the thread.
- Questions wait for an answer. Human waiting times occupy neither a job container nor a Windmill worker.

Windmill takes care of the **job queue, workers, job logs and job status**. The small Factory API takes care of the YAML transitions, plan approvals, Git handoffs and interface. This version does not yet import the Factory as a native Windmill flow. This is a deliberate MVP limit, not a recreated Windmill interface.

Every automatic station starts its own Docker container with a fresh checkout of the input commit. The container receives neither the Docker socket nor the API key. Model calls run through a connection to the API limited to this job. `.git` is write-protected in the job. Only the controlled handoff step writes the commit.

OpenSpec documents are under `openspec/changes/factory-<id>`, station output under `.factory/<id>/<job-id>/result.json`. The result job also creates `result.patch`. Container logs are stored locally outside Git. Before pushing, commits are visible in the private Factory mirror and in the interface. Git credentials are used only for clone/fetch/push.

## Control resources directly in the Factory

**Factory properties** shows shared RAM and temporary storage limits; every AI or script station also shows its effective values and their origin. Through **Continue editing in the chat**, write for example: “For the Factory 4 GiB RAM and 2 GiB temporary storage; for Check patch & tests 6 GiB RAM and 3 GiB temporary storage.” The agent creates a checked proposal. Shared changes color the Factory green, process settings the corresponding station. Only **Apply changes** saves.

The gear next to a storage value also allows RAM and temporary storage to be edited directly. “This process” sets values only for the selected station; “Shared Factory default” changes this Factory's default. In the dialog, individual settings can be reset to inheritance. Only **Save values** applies the change. An ⓘ directly after every storage value shows its origin on hover or tap. If a chat proposal is open, editing stays in the chat; configuration changes made in the meantime are detected when saving.

The optional configuration in `factory.yaml` is:

```yaml
resources:
  memory_mb: 4096
  tmp_mb: 2048
stations:
  verify:
    # The existing label, kind and transitions are kept.
    resources:
      memory_mb: 6144
      tmp_mb: 3072
```

The example shows only the additional fields. Both values are whole MiB and must be set together. Order: **Process → Factory → Instance**. Without its own `resources`, the process inherits the Factory default. These fields are not allowed for human stations.

When an attempt starts, the effective resources are saved per station. Later changes to the Factory or instance do not change this attempt; new orders and manual repetitions use the current configuration. The values actually used are also in the visit details. Older attempts without a resource snapshot keep using the earlier resolution at container start.

**Temporary files count towards the RAM limit**; the 2 GiB are not reserved in addition to the 4 GiB. Several jobs active at the same time share the available host RAM. These settings do not enlarge a Docker disk and install no missing tools or services.

The shared instance default stays optionally configurable as a fallback value:

```sh
.venv/bin/python scripts/configure-runner.py --memory-mb 4096 --tmp-mb 2048
```

Without arguments, the program shows the fallback value. Instances without a saved default use 1 GiB / 256 MiB. A configured Factory or process setting always takes precedence.

## Runtime and limits

- **One trusted operator**, one API process. The access link allows management of repositories, models and jobs. No multi-tenant operation, no user roles and no public hosting without TLS and additional access protection.
- Access keys and provider access are stored in `.local/` with restricted file permissions. The database is not additionally encrypted. Never publish this directory.
- OpenAI Responses, OpenAI-compatible Chat Completions and Anthropic Messages have been checked end to end against a local external test provider. The existing Codex model connection was also checked with a real response and a tool call including its return. No GeldSpur run was started and no provider was automatically saved as active access. Detection takes place only in the server environment; a Compose container sees host configurations only if the operator explicitly makes them available.
- The default runner image contains Python, Git, curl, uv and mise. The local instance mounts uv and mise read-only from the host. Project dependencies and Node versions can be installed within the job. An application with databases, browser libraries or additional services needs a suitable test environment or its own runner image. In particular, GeldSpur's full backend/browser suite was not run here.
- Slack access can be checked with `auth.test` and saved. Automatic Slack messages, questions through Slack and external CI pipelines are not yet implemented. Feedback appears in the built-in Factory thread. No messages are sent to third parties.
- VPS/Docker is the first way of operating it. A Kubernetes job executor is not yet implemented.
- Approvals and queue state survive an API restart. An interrupted active job is stopped in a controlled way after a transport error; there is no automatic repetition of arbitrary external side effects yet.

## Start on a normal Docker host

```sh
python3 scripts/start-compose.py
```

This builds the runner and API, starts Postgres and Windmill and binds the interface to `127.0.0.1:8787`. The access key is then in `.local/compose/ui-token`. Git HTTPS repositories need no further host mounts. Local checkouts would have to be mounted in the API container explicitly.

The syntax of the Compose configuration has been checked, but it was not fully started in this particular environment: Docker storage is scarce and the ARM kernel uses 16 KiB pages, with which the published Windmill binary does not start directly. The running local instance therefore uses Windmill **1.600.0**, Postgres **18.6**, a separate worker and QEMU 7 for the original x86 binary. The normal Compose images do not need this local workaround on a usual 4 KiB Linux host. Before operating a public server, check a current supported Windmill version separately.

Restart local services:

```sh
.venv/bin/python scripts/start-local-runtime.py
.venv/bin/python scripts/connect-windmill.py
.venv/bin/python scripts/serve-local.py
```

Stop: `python3 scripts/stop-local.py`. This stops only the services and job containers recorded in this instance; files and databases are kept. Compose: `docker compose --env-file .local/compose.env stop`.

## Checks

```sh
uv venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/ruff check app tests scripts
.venv/bin/ruff format --check app tests scripts
node --check static/app.js
node --check static/run-status.js
npm install
npx playwright install chromium
.venv/bin/python -m pytest tests -q
.venv/bin/python scripts/test-browser.py
node tests/status-browser.cjs
node tests/home-browser.cjs
node tests/reader-browser.cjs
node tests/chat-browser.cjs
node tests/chat-history-browser.cjs
node tests/designer-browser.cjs
```

Integration tests need the local Windmill server, the worker and the runner image. Only the external model interface is replaced; HTTP, job queue, containers, check commands, approvals, artifacts and Git branches are real. Browser checks need Playwright (`PLAYWRIGHT_MODULE`) and Chromium (`CHROMIUM_PATH`). `tests/status-browser.cjs` additionally uses controlled API responses to check the status transitions, identical colors in hall and list, process dialogs and phone views, without starting jobs or allowing API write access. `tests/designer-browser.cjs` uses controlled responses without write access to check green proposals, property comparisons, keyboard operation and the distinction of outdated/invalid proposals. Test runs work in their own repositories and data directories; they do not appear in the user's Factory.

## Interface and model connections

The wordmark, BrandMark graphic, typographic hierarchy and colors come from the current Deploy Your Startup website (`#18191b`, `#e7e7e4`, `#9cbedc`). The original factory artwork is kept. Repository and model provider have independent forms that keep their input drafts.

Codex configuration is read from `CODEX_HOME` or `~/.codex`. Only configured model API access (provider bearer or API key) is taken over; OAuth subscription data is not reinterpreted as general API keys. Keys do not leave the server-side connection towards the browser or job containers.

Sources: [Codex models](https://developers.openai.com/codex/models/), [Codex authentication](https://developers.openai.com/codex/auth/), [Codex configuration reference](https://developers.openai.com/codex/config-reference/), [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling).
