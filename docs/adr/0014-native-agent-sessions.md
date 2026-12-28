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
| Docker and Docker Compose, with bind mounts and published ports | Yes, since 26 December 2026. See below |
| Personal connectors, sign-ins, MCP servers, pushing and deploying | No, on purpose |

A station without `harness` has none of the native tools. Set it on each agent station.

## Docker Compose in a session

The first `docker` command of a visit starts a private rootless engine beside the session. It shares
the session's network, so published ports are on `localhost` for the agent and its browser. It also mounts
the volumes of the session at the same paths. A bind mount such as `./backend:/app` therefore works. The
Factory's own `shell` tool still cannot offer that.

- The driver announces the request, the worker passes it on and the host runner starts the engine.
  Neither the session nor the engine receives the Docker socket of the host. The login of the visit stays outside
  the engine's mounts.
- Only the engine's outer container is privileged, as for other stations. Use it for trusted repositories only.
- Every visit gets a new engine. Images, containers and named volumes end with it. A later
  station or a continued session has to start the stack again.
  Public images come from the shared image cache below. The engine still unpacks them on every visit, and the
  first use downloads them. Plan the station's time limit for it.
- The engine may use up to 5 GiB in addition to `runner.memory_mb`. A visit without a `docker`
  command starts none.
- The engine is rootless. Files that a container writes as root belong to the agent. A container with
  another user may not be able to write to a mounted folder.
- Ubuntu 24.04 and later restrict user namespaces, which a rootless engine needs. CI sets
  `kernel.apparmor_restrict_unprivileged_userns=0` for its test. Docker Desktop needs no change. If the engine does not
  start, the `docker` command reports it and the runner log names the reason.
- A program that opens the Docker socket itself, such as Testcontainers, needs one `docker` command first.

The host runner writes the events of a session and renews the times of that file while it runs. Docker
Desktop otherwise shows a worker container the added lines only when the session is over. The engine request,
the live transcript, tool durations and a budget stop all depend on it.

### Shared image cache

Added on 27 December 2026. The local runner keeps one container, `factory-image-cache`, for the engines of
all runs, native sessions as well as other stations. It stores public images from Docker Hub, `ghcr.io`, `quay.io`,
`gcr.io` and `mcr.microsoft.com` the first time a run pulls them. There is no list of images to maintain.

- We share downloads and not the data folder of an engine. Two engines cannot use one data folder at the same
  time, and containers or volumes of one run would reach the next.
- The cache runs the official registry in proxy mode. It accepts no uploads, so a run cannot replace an image
  for another run. It has no registry login, so private images are not cached.
- For a tag, the cache asks the original registry for the current version. If the cache is missing or
  fails, the engine downloads directly.
- A download expires after 14 days. The data is in the Docker volume `factory-cache-images`.
- The engines use the networks `10.100.0.0/24` and `10.101.0.0/16` inside. The Docker defaults would hide the cache.
- Images that a project builds and their build steps are not shared.

On one Mac, pulling PostgreSQL, Node, two sign-in images and building on a Python image in a new engine took 205
and 221 seconds without the cache and 35 seconds with a filled cache. The first run with an empty cache took 219 seconds.
`tests/native/test_image_cache_live.py` covers sharing, isolation and the direct download.

`tests/native/test_agent_session_live.py` starts a stack through both real CLIs and opens it in Chromium.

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
- `agent_turns` does not apply. Time and token limits do. Codex reports usage after a tool
  returns, so a budget can stop one call late.
- The provider's terms decide whether a subscription covers unattended use. API access is the
  documented default for automation.
