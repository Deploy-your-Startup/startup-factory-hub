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
