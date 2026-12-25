# ADR 0015 · Order attachments

Accepted on 23 December 2026. Extends [ADR 0010](0010-station-inputs-and-outputs.md).

## Context

An order was text only. Screenshots, PDFs and spreadsheets often describe a wish better.
Windmill stores job arguments in its database, so file contents must not travel through jobs.

## Decision

- The interface streams an upload into `attachments/inbox` on the Factory volume. It mounts
  only this folder. The request sends IDs and names to Windmill. An inbox file that no order
  uses is removed after 24 hours.
- The Hub moves files to `attachments/orders/<order>` when it accepts an order, an answer or
  a plan change. The run records name, size and SHA-256. All attempts share the originals.
- Attachments are order context like the task. They are not station `inputs` and need no
  declaration in `factory.yaml`. Every agent visit that receives the task gets fresh
  copies and their paths in `context.attachments`. Checks and the pull request author get none.
- Copies stay outside the checkout: beside it for Factory tools, in `/session/attachments` for
  native sessions. A sandboxed command sees only the checkout, so its copies use the protected
  `.factory-inputs-` prefix that never enters a commit. They are removed after the visit.
- A station should read files the way an owner's own Claude Code or Codex session does: look at the
  file, write a short script, render pages and look at them. The worker image contains the programs,
  and the prompt of a visit with attachments contains a short guide. Python packages for documents
  live in `/opt/documents`, apart from the Hub and from project environments.
- Stations with Factory tools get `view_image` for local images. The last eight stay visible. The
  Hub also shows a bounded number of attached images at the start. Media types come from the content,
  not from the file name. Sandboxed stations and stations with fixed tools do not get this tool.
- The Hub converts nothing. Prompts treat files as untrusted data and require an agent to name
  what it could not read.

- A channel adapter uploads into the same inbox with its capability and sends the IDs with an opening
  message or a text action. A capability covers one factory, one channel and named people.

## Limits

- Uploads require local access or the capability of a bound [channel](../channel-api.md). Managed credentials and remote installations refuse them.
- Speech in audio and video is not transcribed. A `runner.image` of a project needs its own programs.
