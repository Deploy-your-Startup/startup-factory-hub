# Startup Factory: comparison with Philipp's concept

As checked on 7 December 2026. The comparison covers the published website, the actual changes of the two PRs and the local Windmill PoC. The Kubernetes and CLI tests from the PR descriptions were not run again here.

## Result

The visions fit together well: a versioned production line leads from an order through planning, human approval, implementation, checks and independent review to a result. Jobs pass on their results explicitly. Rework is limited. The human decides on adoption.

The website is an interactive presentation of this vision. Its example visits and measurement series are explicitly invented; the browser control shows an example process. Our PoC, by contrast, executes real jobs through Windmill and creates real Git commits, but has a narrower range of functions. The two linked PRs mainly supply building blocks for operation and access. They are not the implementation of all the website's functions.

## What matches and what is missing

| Topic | Philipp's website / concept | Our PoC | Assessment |
|---|---|---|---|
| Production line | `factory.yaml` with workflows, named implementations (`uses`), stations, transitions and artifacts | `factory.yaml` with ten stations, `kind`, `next` and limits; concrete jobs in the Python runner | Same basic idea, different schemas that are currently not interchangeable. |
| Preparation | `feature.prepare` checks and pins an existing brief and scenarios | `specify` has an agent write the specification | Related in content, but with different responsibilities. A preflight must not simply replace the specification. |
| Plan review | Findings go to the human approval together with the brief | `revise` first goes back to the specification; questions wait for the human | The desired return rule must be defined explicitly when integrating. |
| Human approval | Mandatory before the build | Bound to the approved Git revision | Good match. |
| Implementation and checks | Clean copy, candidate patch, fixed check commands | Own Docker container and checkout per automatic station; Git handoff | A practical basis already exists. The PoC lacks Kubernetes jobs. |
| Evidence | Every acceptance scenario needs a passed test that was actually executed | Commands, exit codes, logs, plan and review | A green command does not prove complete scenario coverage. Structured test reports and assignment are missing. |
| Rework | A deterministic step returns findings and counts rounds | A separate AI station writes repair instructions; transitions and limit in the coordinator | Same loop, different job type. More than a rename. |
| Startup interface | `factory-interface.yaml`: named actions, reports, resources, skills and rules from a pinned commit | Repository dialog with check commands, permitted paths and runner image; automatic detection of some commands | The most important next contract for the integration. The PoC does not read the file yet. |
| Models and connectors | Engine, model, instructions and skills per station | One selected model connection per run, frozen at the start; Git and local thread | No models per station, Slack connection or CI triggers. |
| Insight | Inputs, inner steps, outputs and repeated visits; tokens and cost | Visit history, input/output commit, station result, container logs, files, diff and duration | The new UI shows this real data. Model interactions, skill reads and cost are not yet fully recorded. |
| Settings and trial series | Compare individual settings, budget, cost per checked patch | Time, turn and repetition limits; no cost budgets or trial series | The website's controls do not prove that our backend implements these rules. |
| Result | Checked patch; PR and merge by the human | Checked result branch; pushed on click; no automatic PR, merge or deployment | Very similar. The target convention for patch, branch and PR should be unified. |
| Portfolio | One hall per startup, shared overview | Several repository entries possible, one selected run each; no connection to a portfolio registry | `projects.yaml` and workspaces from the template are sensible starting points. |

## PR 57: persistent workspaces on Kubernetes

[Startup Factory Template #57](https://github.com/Deploy-your-Startup/startup-factory-template/pull/57), checked at `2eb054636181738178dba5bb5994fde47efd1370`, open and marked **DO NOT MERGE**.

The changes contain a pinned ARM64/AMD64 image with T3 Code, Codex and Factory tools. Every workspace gets its own namespace, service account, persistent home storage and browser pairing. Optional components include separate GitHub and Kubernetes identities. The Factory workspace may reach the startups authorized by the owner; a startup workspace should reach only its own resources. All threads of the same T3 server share its permissions.

`registry.sh` also checks whether a given checkout really corresponds to the registered repository. This check is reused for the coding sandbox, cluster status and Sprowi.

**Distinction:** A persistent T3 deployment is an interactive workspace, not a fresh Kubernetes job for every station. For our requirement, the execution layer still needs short-lived jobs with specifically provided code and restricted access. T3 can complement the human workspace but automatically replaces neither the process contract nor Windmill's job queue.

The PR description reports real tests of two separate identities in two namespaces of a K3s cluster, image builds of both architectures and persistent T3/Codex communication. It explicitly describes cross-cluster access and a repository-limited GitHub installation as not proven live.

## PR 148: name the scope of access clearly

[CLI #148](https://github.com/Deploy-your-Startup/cli/pull/148), checked at `1eb663adad3b7213bc5d8935c96d77e6e58c6d78`, open and marked **DO NOT MERGE**.

The PR adapts the README, installable agent instructions, CLI help, success messages and related tests. It explains Factory sessions with portfolio access and separate startup sessions. `startup cluster connect` and `startup ansible kubeconfig` are correctly described as access with cluster administrator rights. A preset namespace does not restrict these rights.

**Distinction:** This PR introduces no workflow runner and no automatic granting of permissions. It clarifies the existing access and the separation needed. This fits our vision but is not a finished connector layer.

## Recommended shared architecture

1. **One process contract:** Examine the Factory schema and startup interface from Philipp's approach as shared target contracts. Map our ten stations to them explicitly, including specification and feedback. Do not maintain two independent process definitions.
2. **One instance decides on transitions:** If the shared Factory runner already implements approvals, artifact types, budgets and loops, integrate it. Windmill takes over the execution orders and feedback. Our previous coordinator must then not enforce different transition rules in parallel.
3. **Two lifetimes:** Persistent workspaces for human and agent as in PR 57; short-lived containers or Kubernetes jobs for the automatic station visits. A persistent chat and an isolated production step serve different purposes.
4. **Targeted connections:** Repository access for checkout and handoff, model access through the mediation layer, further tools as explicitly configured actions. Administrative identities stay in the owner's area.
5. **One shared event format:** For each visit, input and output artifacts with commit/hash, actions executed, result, duration, model configuration and usage actually measured. Missing measurements are called unknown, not zero euros.
6. **The UI reads real states:** Shared hall renderer, with YAML and project contract next to it and visit details below. A control becomes active only when the runner and validation actually support its effect.

## Implemented in this PoC

- The same hall and rocket renderer as on the website, connected to the ten real stations and states of our runner.
- Stations and model access on the left, hall in the middle, active YAML on the right. For a selected run, the display comes from its saved configuration.
- Project connection with the actual repository, base revision and check commands.
- Selection of individual station visits including earlier rework rounds, with input/output commit, result and job output.
- The model actually saved and the measured visit duration. Tokens and cost are shown as not recorded.
- Original factory artwork kept as a separate reference view.

No PRs were merged, no clusters changed and no GeldSpur feature started. The interface does not migrate the backend contract to Philipp's schema. That is the next integration step, not a pure design change.

## Sources

- [Published Factory page](https://deploy-your-startup.com/ai-factory/)
- [Website source revision](https://github.com/Deploy-your-Startup/deploy-your-startup-website/tree/260a5202d42e780a026c09862b074a9f8dee7eb0/frontend/src/factory): in particular `line.ts` (example process), `hall.mjs`, `rocket.mjs`; the page marks the presentations of observability and trial series as examples.
- [PR 57: changes](https://github.com/Deploy-your-Startup/startup-factory-template/pull/57/files)
- [PR 148: changes](https://github.com/Deploy-your-Startup/cli/pull/148/files)
- Local PoC: `factory.yaml`, `app/core.py`, `app/server.py`, `app/step.py` and `static/`.
