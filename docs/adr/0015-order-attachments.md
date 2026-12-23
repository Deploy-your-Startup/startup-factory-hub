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
- Stations with Factory tools cannot open images. The Hub shows them a bounded number directly.
  Media types come from the content, not from the file name.
- The Hub converts nothing. Prompts treat files as untrusted data and require an agent to name
  what it could not read.

## Limits

- Uploads require local access. Managed credentials and remote installations refuse them.
- The conversation API accepts text only.
- The worker image has no programs for Office files, PDF pages or audio yet.
