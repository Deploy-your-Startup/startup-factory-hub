# ADR 0014 · Native agent sessions

Accepted on 22 December 2026. Extends [ADR 0004](0004-factory-engine.md) and
[ADR 0007](0007-project-harness.md).

## Context

The Hub used Claude Code and Codex only as model endpoints. Every model turn started a new
process that received the whole conversation as one text. The agent had the Hub's `shell` and
nothing else: it could create a screenshot but never look at it, and an application stopped
together with the command that started it.

Between 8 and 22 December, 82 implement visits with usage data needed 3,026 such processes.
Of 21 failed implement visits, 14 stopped at the limit for model calls. These figures show the cost
of the design. They do not prove that native sessions write better code. Compare that per project.

## Decision

An agent station can declare a harness. The names follow the
[Open Factory Specification](https://github.com/warpdotdev/open-factory-spec), while
`factory.yaml` keeps its own version 1.

```yaml
implement:
  harness: {type: auto}      # auto, claude-code or codex
  runner: {memory_mb: 4096}  # optional, also image
```

- One visit is one conversation of the unmodified CLI with its own tools. `auto` picks the CLI that
  fits the selected model access. An explicit type rejects an order with a different access.
- Every visit runs in a fresh container without Factory data, Docker socket, Linux capabilities or
  root. It receives the checkout with its history and one short-lived login.
- Windmill keeps the flow, waits and approvals. The Hub keeps budgets, evidence, the write
  policy, the commit and publication. An agent result never replaces a check.
- Reviewers and other reading stations work on a disposable copy. For building stations only files
  Git would track come back. Git metadata and links that leave the checkout are refused.
- A reached budget stops the container and saves the conversation. After the owner's decision
  a new container continues it. The time limit saves the allowed changes.
- Without `harness` a station behaves exactly as before. Saved runs keep their graph.

`tools`, `tool_policy` and an active `sandbox` cannot be combined with a harness. The CLI brings
its own tools, so accepting these settings would silently drop a restriction.

## What a builder can do compared with a direct session

Checked on 25 December 2026 in a session container with the checkout of a real Django project.
`tests/session-parity.sh` repeats the tool part of this check without a model.

| Ability | Builder with `harness` |
| --- | --- |
| Shell, file edits, search, Git history | Yes |
| Change and add files in every folder | Yes, since the archive names every folder |
| Install dependencies, internet access | Yes. Downloads are cached per project |
| Own PostgreSQL through `pg_virtualenv`, lint, integration and browser tests | Yes |
| Start the application, use it in Chromium, open screenshots | Yes |
| Keep a server running between commands | Yes |
| Read office files, PDF, audio and video attachments | Yes |
| Project skills | As files to read, not as commands |
| Docker and Docker Compose | No. Such a project cannot run its full stack here |
| Personal connectors, sign-ins, MCP servers, pushing and deploying | No, on purpose |

A station without `harness` has none of the native tools. Set it on each agent station.

## Why not the Windmill AI sandbox

Windmill documents [the same pattern](https://www.windmill.dev/docs/core_concepts/ai_sandbox): a script
runs the full CLI in an isolated environment with a volume. Our AGPL source build of 1.910.0 answers
"Volumes are not available in OSS", and nsjail needs extra privileges for every worker. The official
image contains proprietary parts, and its license does not allow modifying or wrapping it. The Hub
does both. The existing host runner already owns Docker, so it starts these containers too. The
driver does not know who started it. A later Windmill sandbox can replace the runner.

## Limits

- The agent can read the access token of its own session. It never receives a renewal token, an
  access for another provider or a Git credential. An API key does not expire by itself, so use
  a restricted key for sessions.
- The container has open internet access. Only use it for repositories you trust.
- Downloads persist in one Docker volume per project. A builder and a reviewer share it.
- Docker Compose inside a session is not available yet. Such stations keep the Factory tools.
- `agent_turns` does not apply. Time and token limits do. Codex reports usage after a tool
  returns, so a budget can stop one call late.
- The provider's terms decide whether a subscription covers unattended use. API access is the
  documented default for automation.
