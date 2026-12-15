#!/usr/bin/env bash
# Run only inside the disposable CI server with a freshly seeded database.
set -euo pipefail
api=http://localhost:8000/api
token=$(curl -fsS -H 'Content-Type: application/json' --data '{"email":"admin@windmill.dev","password":"changeme"}' "$api/auth/login")
auth="Authorization: Bearer ${token//\"/}"
job=$(curl -fsS -H "$auth" -H 'Content-Type: application/json' --data-binary @- "$api/w/admins/jobs/run/preview_flow" <<'JSON'
{
  "path": "f/factory/upgrade_check",
  "args": {"n": 10},
  "value": {"modules": [
    {"id":"prepare","value":{
      "type":"rawscript","language":"bash","tag":"factory-control",
      "content":"payload=\"$1\"\nset -eu\necho \"$payload\" > result.json\n",
      "input_transforms":{"payload":{"type":"javascript","expr":"JSON.stringify({n:flow_input.n+1})"}}
    }},
    {"id":"finish","value":{
      "type":"rawscript","language":"bash","tag":"factory-work",
      "content":"payload=\"$1\"\nset -eu\necho \"$payload\" > result.json\n",
      "input_transforms":{"payload":{"type":"javascript","expr":"JSON.stringify({n:results.prepare.n+1})"}}
    }}
  ]}
}
JSON
)
for _ in {1..90}; do
  state=$(curl -fsS -H "$auth" "$api/w/admins/jobs_u/get/${job//\"/}")
  if jq -e '.type == "CompletedJob" or .success != null' <<<"$state" >/dev/null; then
    jq -e '{success,result} | debug | .success and .result == {"n":12}' <<<"$state"
    exit 0
  fi
  sleep 1
done
echo "Timed out waiting for the two-worker test flow" >&2
exit 1
