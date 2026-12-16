# ADR 0006 · Approve process changes and save them in Git

Decision of 14 December 2026. Clarifies ADR 0003 and replaces the inheritance from
portfolio and saved Hub settings described there.

Every startup has its own `factory.yaml` and `factory-interface.yaml`. The initial
process file normally comes from the startup template. The Startup Factory
repository contains no shared process file. The process definitions are neither
inherited nor copied from the workspace. If an older startup lacks the files, the
Hub can prepare their creation against its built-in engine defaults; the approval
writes them to this startup only.

The factory overview, designer and order form show missing file names and link
to **Configuration → Startup setup**. Initialization starts there with
**Initialize**. For this, the Hub reads project files and common build and test
definitions at the current Git revision; the agent can research further files or
ask about missing commands. The proposal may only create the missing contracts.
Existing files are not changed and project commands are not executed. A separate
approval writes the files.

The Hub reads the active process definition from the connected Git branch. The chat
and the manual designer settings create reviewed changes to these files. The human
approval applies to the repository, branch, base commit and file diff. The fixed
write path may only change `factory.yaml` and `factory-interface.yaml`. The agent
itself receives no general shell and no additional Git write permissions.

Applying creates a commit and pushes it to the configured branch without force. It
requires write access to that branch. Protected branches, outdated proposals and
unsaved changes in a local source checkout lead to a visible error. There is no
substitute store for active processes if Git refuses the write. Anyone using a
protected main branch must connect a suitable process branch or adopt the change
externally through the usual pull request route.

Windmill continues to store conversations, approvals and execution data. An order
records the resolved configuration and the Git revisions used. A later process
commit does not change an old order. Earlier Hub configurations are not deleted;
the editor can load them as a draft for an explicitly approved migration. They do
not override Git.

The Hub's generic engine template remains available through `extends: hub`. It
describes supported operations and binding approval limits. This is not
inheritance of a process definition from the workspace.

Behavior tests: `tests/native/test_process_files.py` checks real local Git
repositories, missing interfaces, competing changes, other startups that stay
unchanged and workspaces without a shared process file.
`tests/native/process_files.py` and `tests/process-files-browser.cjs` check approval
and saving through the interface and real Windmill jobs in the isolated test
workspace `factory-process-test`. The model provider is a local test double; no
external models are called.
