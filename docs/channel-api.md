# Conversation API v1

The local Hub accepts JSON POST /api/v1/conversations. Issue a short-lived bearer offline with
issue(key, {factory, channel, actors, expires}) in scripts/channel-api.mjs using the local UI key.
Expiration is Unix time in milliseconds. Give only the resulting capability to a trusted adapter.
Bind one adapter to one channel and factory. The adapter authenticates platform users and asserts
their actor IDs. Every allowed actor may start orders and decide on this line. Never expose this
credential to end users. Rotate the key to revoke all capabilities. Use loopback or protected TLS.

Send {channel, actor, thread} for a current snapshot. Add {start:true, event, text} to open a
thread once. Add {action, event} to use a returned button or {action, event, text} for text input.
Use a stable event ID across retries. A stale action returns HTTP 409. Only the current snapshot
is returned, including run, revision, text, terminal and actions with id, label and input.
Compare revisions to skip unchanged messages. Poll active orders only. Keep the binding after
completion to prevent replays. Recover delivery by reading the same thread again.

## Files

Upload each file first: POST its bytes to /api/v1/conversations/attachments with the same bearer and the
headers X-Factory-Channel and X-Factory-Actor. The response contains id and size. Then add
{attachments:[{id, name}]} to the opening message or to a text action. The limits and the handling of
[order attachments](adr/0015-order-attachments.md) apply: 20 files and 200 MB per order, 50 MB per file.
Keep the IDs across retries of one event. An unused upload expires after 24 hours. HTTP 422 returns a detail
to show to the person, for example when a file expired or an order has too many files. Nothing was submitted.
Only adapters download from their platform. The Hub never receives platform tokens or file addresses.

## Boundary

The Hub maps the capability to one native Windmill action on factory-control. Existing scripts
own workflow execution, questions, gate validation and resume. The selected factory's feature
line defines its stations, outcomes and documents. The client never supplies a transition or
a repository. Tool grants, budget changes, restarts beyond the limit and oversized reviews stay in the Hub.
