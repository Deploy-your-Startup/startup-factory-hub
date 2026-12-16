# Product review

Open **Product review** at Sprowi, or **View result** at the result station.
Choose a delivery and a scene. The arrow keys in the selection field switch the
comparison. A click enlarges the image. The Hub reads the checked image pairs from
the private data volume on demand. Authorized workspace users with access to the
action can read the images in the Windmill job results. Use synthetic data only.

## What the line decides

Set this under `workflows.feature.publish` in `factory.yaml`. These fields extend
the existing configuration. The decision needs a confirmation for the displayed
delivery commit.

| Field | Default | Option |
| --- | --- | --- |
| `on_accept` | `record` saves the approval | `merge` requests a regular merge of the reviewable, open PR after confirmation. Requires `mode: pull_request` and `draft: false`. |
| `on_reject` | `record` discards the result in the Hub | `close_draft` closes the corresponding draft. Requires `mode: pull_request` and `draft: true`. |
| `preview_resource` | empty | ID of a JSON resource for a preview |

GitHub checks the merge itself. Permissions and branch rules still apply. If the
revision has changed, an approval is missing or a check is running, try again
later. The Hub does not activate a merge queue. For a single order, **Start
rework** creates a new attempt with an extended task description. The previous
delivery is kept. For running orders, **Cancel** remains available.

## Offer a preview

The project runs the preview itself and is responsible for test data, access and
shutdown. For an existing preview, add the entry
`preview.web: {path: docs/preview.json}` under `resources` in
`factory-interface.yaml`. Select `preview_resource: preview.web` in the line.
Example content of the file

```json
{"url":"https://demo.example.org/features/{sha}/","hint":"Try it with the demo account."}
```

The Hub replaces `{sha}` with the full delivery commit. Local URLs such as
`http://127.0.0.1:8080/` are also possible. A fixed URL can change. On its own it
does not prove a checked revision. Do not enter tokens, passwords or signed URLs.

For an environment started later, the operator can provide
`previews/<run-id>/<delivery-sha>.json` in the same format in the private data
volume. This entry takes precedence. Optionally, `expires` hides the link from the
given time, as Unix time in seconds. Delete the file to remove the assignment.
Shutting the preview down remains the operator's task. The Hub renders the link in
a new tab and does not call the URL on the server side.

## Run a project action at the end of delivery

For trusted projects, include `compose.preview.yaml` after the base Compose file
in COMPOSE_FILE when starting the Hub. This opts in one local slot, bound to
127.0.0.1:18993 (override FACTORY_PREVIEW_PORT). Keep this port free.
Windmill OSS 1.910 runs the existing checkpoint and stores the owner's decision.
A preview outlives that job. The separate service supervises the process without
a Docker socket, Windmill credentials or access to the Hub data outside its queue.
It is for trusted projects only. Use synthetic data and no secrets.

An example of the final station in a release line in factory.yaml:

```yaml
preview:
  uses: action
  action: scripts.preview
  preview: true
  on: {pass: publish, failed: stop}
```

Declare the command under actions in factory-interface.yaml:

```yaml
scripts.preview: {argv: [bash, scripts/demo.sh]}
```

The service extracts the verified delivery from Git into a temporary directory.
The command receives FACTORY_SHA, FACTORY_RUN_ID, FACTORY_PORT and
FACTORY_PREVIEW_FILE. Bind the HTTP server to 0.0.0.0 on that port and keep it
in the foreground. Atomically write a small JSON file to FACTORY_PREVIEW_FILE,
for example `{"path":"/demo/","hint":"Explore the sample team."}`.
The service supplies the origin. Only HTTP 200 on that path unlocks publication.
Without preview: true the command must exit with code zero instead.

Allow up to 180 seconds including queue time. A busy or absent slot can block
publication. Open Product review after startup. Approval, discard, rework or
24 hours ends the process group and removes its temporary files. Handle SIGTERM
for any child services. A restart ends the preview. A fresh attempt gets its own
directory. This action is terminal and does not run on a separate integration
handoff. Existing manual preview links continue to work on unmanaged runs.
