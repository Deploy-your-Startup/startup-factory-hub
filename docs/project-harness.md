# Use project packages locally and in the factory

The entry point is a Git commit in the startup. For example, create
`harness/export/SKILL.md`, `harness/export/references/roles.md` and
`harness/export/scripts/policy.py`. In the skill, describe when the agent should read the
reference and call the action `scripts.policy`. The folder may also contain assets. A package
grants no execution rights.

The startup's `factory-interface.yaml` contains the available resources and fixed commands.
Adapt the test command to your project.

```yaml
version: 1
resources:
  skills.export: {path: harness/export}
actions:
  scripts.policy: {argv: [python3, -B, harness/export/scripts/policy.py]}
  checks.test: {argv: [python3, -m, unittest]}
```

The `factory.yaml` makes the selection for each agent station.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations:
      specify:
        skills: [skills.export]
        available_skills: []
        tools: [scripts.policy]
      verify:
        checks: [checks.test]
```

In the designer, select the packages and project actions under **Skills** and check the Git
diff. A package belongs either in `skills` or in `available_skills`. Under `skills`, the
harness activates the package before the first model request. For on-demand use, the agent
initially sees only the ID, description and Git tree. It can then call `activate_skill` itself.
A path to a single file remains a text instruction. The built-in `skills.grilling` and imported
`skills.codex.*` remain text. For your own Grill me package, use a different ID such as
`skills.grill-me`.

## Interactive

Start the script from the startup repository. Use the absolute path to the Hub checkout or add
its `scripts/` directory to the PATH. Git, Python 3 and uv, or the Hub's configured Python
environment, are sufficient. Windmill and a running Hub are not required locally.

```sh
startup-harness --station specify list
startup-harness --station specify activate skills.export
startup-harness --station specify read skills.export references/roles.md
startup-harness --station specify run scripts.policy
```

The command reads the `feature` line, or the first line without one. Select another line of the
startup with `--workflow bugfix`.

For local agents, state in the project instructions that they first read `list`, load selected
packages with `activate` and follow their instructions within the order. The commands return
JSON for Codex, Claude Code or a human. Every CLI call is independent. `read` activates the
package concerned, `run` checks the required packages. Commit changes to contracts and packages
first. Project actions run in the current working directory and can therefore also see local
application changes. Local results are not approvals.

## Permissions and evidence

- `tools` contains only registered `scripts.*` and `checks.*`. It replaces the station's free
  shell. `tools: []` allows no project actions. Without the field, the previous shell stays
  available. Removing it in the YAML restores the default. Even with a restricted selection,
  fixed hooks and independent check stations stay active.
- `run_action` accepts only the ID. Arguments come from the project contract. Check executable
  project code and indirect dependencies before the start. A command list does not isolate an
  operating system. Run only your own trusted projects on the worker. The local CLI limits only
  its own calls, not the local agent's other tools.
- For packages, the harness reads Git blobs from the pinned base revision. Up to 128 regular
  files per package, 4 MiB each, no symlinks. The entry point and text references are UTF-8 with
  at most 48,000 characters and 256 KiB. Binary assets are available to project commands in the
  checkout. Load references with `read_skill_file`. The restricted station can read named inputs
  and assigned plan documents with `read_project_input`.
- The station details show activation, file calls and actions. The Git tree also identifies
  changes to accompanying files. A successful call says nothing about the quality of the answer.
  Check variants on the same tasks and keep the mandatory checks.
- Windmill OSS 1.600.0 takes care of jobs, workers, approvals and resuming. Git snapshot, tool
  permission and activation receipt are in the shared harness because the local route must work
  without a service. No provider-specific slash command integration is required.

## Migrate existing projects

Rename the project contract with `git mv startup-interface.yaml factory-interface.yaml` and commit
the change. Content and version stay the same. Update the Hub and CLI first. Old commits stay
readable. If both names exist, merge the contents and keep only `factory-interface.yaml`.

## Review agent tool calls in a feature run

In the station editor, open **Tool permissions**. Review the process diff before
saving. An order keeps the configuration resolved from its original Git revision.
For example, the following project `factory.yaml` asks for a decision before each
shell command during implementation. At review the agent can only request
`checks.test`, provided that action exists in `factory-interface.yaml`.

```yaml
version: 1
# Fragment of the project workflow
workflows:
  feature:
    stations:
      implement:
        tool_policy:
          shell: ask
          unknown: pause
      review:
        tools: [checks.test]
        tool_policy:
          '*': deny
          checks.test: ask
```

- Agent stations accept `allow`, `ask` or `deny` for `shell` and individual
  `scripts.*` or `checks.*` IDs in `tools`. A named rule overrides the quoted
  wildcard within the same file. Across files the stricter rule applies.
  A Hub rule that denies shell execution remains binding after a project
  renames the station. With no rule, available calls keep their existing behavior.
- With a policy enabled, `unknown` defaults to `deny`. Choose `pause` to give the agent
  guidance about an unavailable tool. Neither decision executes it. Provide an
  alternative in the response, such as a permitted check. A wildcard never grants
  access to an undeclared tool. With no policy configured, providers keep
  their previous handling, including failures for unsupported calls.
- Fixed steps, required verification and skill activation remain independent of
  these decisions. A shell can run arbitrary commands with the worker's permissions.
  To limit an agent to fixed commands, select project actions and review their
  implementation. A policy alone provides no operating system isolation.
- Windmill suspends the workflow for a decision. The Hub binds the answer to
  the pending request and resumes the saved agent work. A denial can include
  guidance. Use a single approval when repeated execution could have side effects.
  Inspect **Tool decisions** before changing rules for future orders.

This is the Hub's version 1 station configuration. It follows the
[hook design in ADR 0004](adr/0004-factory-engine.md#what-we-adopt-from-hooks).
It does not load third-party hook directories or grant a model's built-in tools.

## Station inputs and outputs

[ADR 0010](adr/0010-station-inputs-and-outputs.md) shows a complete handoff.
An agent returns the declared fields in an `outputs` object alongside `status`
and `summary`. Read incoming values by their qualified names, for example
`context.inputs["verify.scenario_tests"]`. File resources still resolve to
paths. Only the matching incoming transition supplies a value. Include
`inputs` and matching `outputs` on each script that should forward it.
The serialized values are limited to 65,536 characters.

For a candidate review, set `validate_outputs: scripts.validate` and declare
`findings: array` in its outputs. Register the action in factory-interface.yaml:

```yaml
actions:
  scripts.validate:
    argv: [node, scripts/validate.mjs]
```

The worker appends one temporary JSON filename to the argument list. Its
contents are exactly the declared output fields. The validator reads that
file and prints one JSON array with no other output. Return exit code zero
and an empty array for success, or objects containing nonempty strings
`rule`, `file`, `problem` and `fix` for corrections. Keep the response below
24,000 characters. Nonzero exit or invalid output stops delivery. The script
cannot turn a rejecting review into a pass. A reviewer that passes with an
empty `outputs.findings` may add plain text notes in its own `findings`.
They stay on the visit and request no changes. A structured entry there
still requests changes. Findings travel through the
configured rework transition and consume the normal retry budget.
