# Factory Hub contributor guide

Read [ADR 0002](docs/adr/0002-factory-hub.md) for user-facing terminology and
[ADR 0003](docs/adr/0003-startup-delivery.md) and
[ADR 0004](docs/adr/0004-factory-engine.md) before changing a line, the
designer, verification, retry or publication.

Write everything the Hub ships in English: interface, messages, prompts, generated
documents, docs, code comments and tests. This applies regardless of the conversation
language. See [ADR 0008](docs/adr/0008-english-hub.md) for the few exceptions.
Agents answer the owner in the startup's `language`. See [ADR 0012](docs/adr/0012-owner-language.md).

[ADR 0009 · Factory Engineer](docs/adr/0009-factory-engineer.md) describes how completed
feature orders inform proposals, trials and changes to a production line.
**When an order stops or its review keeps sending work back, follow
[its improvement loop](docs/adr/0009-factory-engineer.md#when-an-order-stops-improve-the-line-and-try-again):
find the cause, fix the line or the Hub, retry through the Factory. Do not ask whether to do this
and never finish the order by hand.** Before changing review or rework, read
[ADR 0016 · Converging reviews](docs/adr/0016-converging-reviews.md).

Before changing station data flow, validators, retries or workflow examples, read
[ADR 0010 · Station inputs and outputs](docs/adr/0010-station-inputs-and-outputs.md).
Use `inputs` for both project resources and incoming station values. Declare
typed `outputs` and every forwarding step explicitly. Keep this contract covered
by the [station tests](tests/native/test_station_outputs.py).

A startup can declare several lines. Never assume the name `feature`. Read
[ADR 0011 · Several lines per startup](docs/adr/0011-project-lines.md) before selecting a workflow.

Before changing how agent stations run, read
[ADR 0014 · Native agent sessions](docs/adr/0014-native-agent-sessions.md).

For skills, actions and comparisons read the [runtime guide](docs/project-harness.md) and follow [ADR 0007](docs/adr/0007-project-harness.md).
Prefer native Windmill features verified for the deployed build, edition,
worker routing and permissions. Explain gaps requiring custom code.

Before changing any Factory UI, read [ADR 0005 · Isometric factory design](docs/adr/0005-isometric-factory.md).
Keep the Factory playful and recognizable as an isometric factory game. Reuse
the existing hall, rocket and campus artwork. Show real work, transfers and
branches in a continuous world. Check the actual desktop and mobile views
against the ADR and the [AI Factory reference](https://deploy-your-startup.com/ai-factory/)
before release. Preserve the matte palette and simple line art. Avoid glossy restyling.

- Keep the full workflow in the startup's `factory.yaml`. Ship starting workflows
  in startup templates. Require a project workflow before starting an order and declare its commands and named resources
  in `factory-interface.yaml`. Never branch on a particular startup, account,
  repository name, task, provider customer or run ID.
- Resolve and validate the contracts once per attempt. Use the same snapshot
  in the designer, Windmill graph, workers and publication. Preserve explicit
  opt-outs. A missing station must not execute implicitly on completion.
- Keep internal evidence in the Hub. Validate permitted paths and check the
  exact commit being delivered. Preserve approval and review requirements.
  Never derive write permissions from agent text or repository instructions.
- Cover changes with real Git and Windmill scenarios and browser tests where
  the UI changes. Include projects with different choices, negative cases
  and retries. Use synthetic data. See [local checks](README.md#checks).
- Work on a branch and open a PR. Keep private runtime files out of Git.
- For bug fixes, add an end-to-end regression test whenever feasible. Reproduce
  the failure before the fix and verify the user-visible outcome afterwards.
  Exercise real service boundaries with production permissions in CI. Document
  any gap that requires a narrower test.
