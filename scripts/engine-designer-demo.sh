#!/usr/bin/env bash
# Isolated synthetic Factory workspace. Never point this script at a shared worker.
set -euo pipefail

cd "$(dirname "$0")/.."
mode=${1:-seed}
if [[ "$mode" != seed && "$mode" != verify ]]; then
  printf 'Usage: %s [seed|verify]\n' "$0" >&2
  exit 2
fi
compose=(docker compose --project-directory . -f tests/native/engine-designer.compose.yaml)
demo_url="http://127.0.0.1:${ENGINE_D_UI_PORT:-18962}"
mkdir -p .local/demo/runtime
# The isolated Windmill OSS image starts with its documented local bootstrap
# login. Mark the password file present so the installer can reuse that login.
if [[ ! -f .local/demo/runtime/demo-admin-password ]]; then
  (umask 077; printf '%s\n' changeme > .local/demo/runtime/demo-admin-password)
fi
"${compose[@]}" up -d
"${compose[@]}" exec -T worker .venv/bin/python scripts/install-windmill-native.py \
  --workspace engine-d --data /factory-data --password-file /factory-data/demo-admin-password

native() {
  "${compose[@]}" exec -T -e ENGINE_DEMO_WORKSPACE=engine-d -e ENGINE_DEMO_DATA=/factory-data \
    worker .venv/bin/python "$@"
}
if [[ "$mode" == verify ]]; then
  native tests/native/engine_check.py
  ENGINE_DEMO_URL="$demo_url" node tests/engine-browser.cjs
fi
native tests/native/engine_designer.py seed
factory=$(node -p "require('./.local/demo/runtime/designer.json').factory")
printf '\nDesigner: %s/?fabrik=%s&view=design\n' "$demo_url" "$factory"

if [[ "$mode" == verify ]]; then
  ENGINE_DEMO_URL="$demo_url" node tests/engine-designer-browser.cjs
  run=$(node -p "require('./.local/demo/runtime/designer.json').run")
  native tests/native/engine_designer.py verify "$run" "$factory"
  printf 'Browser evidence: %s/.local/demo\nRun: %s/?run=%s\n' "$PWD" "$demo_url" "$run"
fi
