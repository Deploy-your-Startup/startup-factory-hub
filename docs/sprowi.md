# Sprowi in the Factory Hub

Windmill starts the idea research and the plan review. A local worker in the Hub
operates the Docker Sandboxes. The standard line handles feature orders, approvals,
verification and publication. An old order becomes a new run only when you open the
brief in the Hub and start the run.

## Take over an existing portfolio

1. End old runs. Also pause external schedules and automations in separate clones.
   Back up the portfolio including ignored files. If there is an old LaunchAgent, the
   import shows the plist concerned. Unload only this agent with
   `launchctl bootout gui/$(id -u) "$PLIST"` and move the plist to your backup. Keep
   the time and model.
2. Set `HUB` to the absolute path of the updated Hub installation. In the portfolio,
   run the following commands with Python 3.11 or later.

```sh
python3 "$HUB/scripts/migrate-sprowi.py" .
python3 "$HUB/scripts/migrate-sprowi.py" . --apply
```

The import compares the files by SHA-256. The private copy is in
`.factory-hub/sprowi/legacy/`. Settings, tasks, trials, runs, feedback and history are
additionally in the active data directory `.factory-hub/sprowi/`. Back up this
directory separately and privately. The executable modules come only from the installed
Hub. The import neither starts orders nor activates schedules. Check the previous model
and publication options before the start. The option `publish.enabled` can push ideas to
the configured private repository.

3. With a clean Git state, check the template update. Replace `$VERSION` with the
   approved version. If there are conflicts, check the changes first. The final command
   moves only unchanged leftover files to `retired/` and refuses files that differ.

```sh
startup template update --version "$VERSION" --dry-run
startup template update --version "$VERSION"
python3 "$HUB/scripts/migrate-sprowi.py" . --finalize
mise run test
git status --short
```

4. Check and commit the changes. Keep your own adaptations of the previous skills.
   Remove outdated local copies of `sprowi-task` and `idea-personas` from the agent
   directories after you have backed them up. Transfer project-specific checks from
   `projects/*.json` to `factory-interface.yaml` deliberately. The Hub does not
   activate imported shell commands as feature checks. Ideas stay as Markdown under
   `ideas/`. The way back is a separate checkout of the previous commit with the
   backed-up private history. Stop the new schedule before switching.

## Schedule and local commands

For a manual installation, connect the portfolio once with
`python3 "$HUB/scripts/start-compose.py" --portfolio "$PWD"`. This also initializes new
portfolios. Research needs Node 24, yq, Git, Docker Desktop, a signed-in sbx with
`--skills=off` and a model account. Codex uses the local sign-in, Claude the Keychain
entry `SPROWI_CLAUDE`. Run in the portfolio.

```sh
"$HUB/scripts/sprowi.sh" doctor --engine codex
"$HUB/scripts/sprowi.sh" discover status
"$HUB/scripts/sprowi.sh" discover schedule --engine codex --at 08:00
```

Activate with `--install` only after checking the preview. launchd uses the local time
zone. Other schedulers call `"$HUB/scripts/sprowi.sh" discover run --engine codex` in
the same folder. The command returns a Windmill job ID. The Hub must be running. Without
a connection there is no local substitute run. A completed day is reused.
`ideas --for <project>` explicitly requests further research. Results appear in the idea
workshop after a refresh. In case of errors, check the Windmill job and
`runs/_windmill/<job>/worker.log`.

`select <idea.md> <slug>` creates an experiment plan. Once the measurements are defined,
`new <project> <name> --experiment <slug>` creates a brief for the standard line. Enter
observations in `observation.json` and evaluate them with `evaluate <slug>`. For
feedback, see `discover --help`.

## Tests

`node --test sprowi/*.test.mjs` checks the stations with local test doubles.
`python3 scripts/test-sprowi-update.py <template-checkout>` uses the Startup CLI and the
Git history from v0.1.42. For the Windmill test, use only a fresh, separate Compose test
installation. `FACTORY_HUB_PORT=<test port> python3 scripts/test-discovery-windmill.py`
starts two real jobs with a test archive that has already been checked.

## From research run to order

[Product vision and responsibilities](../VISION.md). Under **Idea workshop → Generate
ideas**, Sprowi starts research with three proposals. Choose new startups or a project.
**Find feature ideas** in the factory opens the same dialog for that project. After the
import, startups take over the defaults from the portfolio file `factory.yaml`. This
example extends the existing feature line.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations: {}
  discovery:
    enabled: true
    focus: Which recurring work can be simplified?
    outputs: {ideas: idea}
```

The catalog currently knows the type `idea` for numbered Markdown cards under `ideas/`.
A startup can change the focus or switch off its entry point with `enabled: false`. The
setting applies to Hub orders.

Under **Schedules** you create [recurring orders](../README.md#schedule-production-lines).
The central idea workshop manages the research schedules of all projects and the focus
**New startups**. In the factory, **Idea development** opens the same line with a fixed
project focus and its own run history. The research creates new cards locally under
`ideas/`. You choose which card goes to the standard line as an order. When a new factory
is started, setup stays with the Startup CLI.

For a separate daily schedule, there is a CLI preview with
`scripts/sprowi.sh discover schedule --for <project> --at 08:00`. Check the private
publication settings before installing it. Scheduled CLI runs can push directly. Avoid
duplicate schedules in the Hub and the CLI.

**Research runs** shows the last 50 attempts with duration, status, commit and available
usage data. The assignment compares path and content. An import keeps the history. The
results are already visible after the local commit. If the private repository is
configured and the last research commit is directly on top of the remote default branch,
`scripts/sprowi.sh discover propose --commit <sha>` opens a PR. Only newly created cards
are allowed. With the explicit option `--merge`, the checked revision is integrated by
merge commit. The command does not wait for pending CI checks. After an external
approval, update the checkout and import the portfolio again.

**Read research → Use idea** passes the text to the existing order draft. For a new
factory, the repository can be connected later. The interface prepares the interactive
call of `startup bootstrap` for the terminal in the portfolio. The CLI sets up the
project. Check domains, costs and infrastructure separately. The draft stays in the tab
until you submit it or reload the page. The animation confirms the state in the Hub. It
confirms neither a repository nor a deployment.

The mobile Windmill test in `sprowi/discovery.integration.test.mjs` needs a fresh
`LINE_TEST_DATA` with the workspace `factory-native-test` and the same data directory as
`/factory-data` in the worker. It checks research, reloading, assignment and founding with
local model test doubles.

If the cards change in the PR, link the reviewed versions to their origin after the normal
merge. For the portfolio import, use
`import --reviewed <Windmill job ID> <full merge SHA>`. The import checks both Git
revisions and all cards against the checkout. The workshop shows the merge and opens the
reviewed versions. The original run receipt stays unchanged.
