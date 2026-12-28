#!/usr/bin/env bash
# Keep the real worker tags and use one work container for the loopback model.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local
# Task folders belong to the root user of the worker. Docker Desktop maps them to the local user.
host=(env)
if [[ "$(uname)" == Linux && "$(id -u)" != 0 ]]; then host=(sudo); fi
FACTORY_DATA_DIR=$(mktemp -d "$PWD/.local/gate.XXXXXXXX")
export FACTORY_DATA_DIR
export POSTGRES_PASSWORD=synthetic FACTORY_WORKERS=1 FACTORY_CONTROLS=1
compose=(docker compose -p "gate-$$" -f compose.yaml -f tests/native/gate.compose.yaml)
cleanup() {
  if [[ -n "${runner:-}" ]]; then "${host[@]}" kill "$runner" || true; fi
  if [[ -n "${model:-}" ]]; then docker rm -f -v "$model" || true; fi
  "${compose[@]}" exec -T worker chown -R "$(id -u):$(id -g)" /factory-data || true
  "${compose[@]}" down -v --rmi local
  rm -rf "$FACTORY_DATA_DIR"
}
trap cleanup EXIT
"${compose[@]}" up -d --build windmill worker control
PYTHONPATH=scripts python3 -c \
  'from compose_admin import bootstrap; from pathlib import Path; import sys; bootstrap(sys.argv[2:], Path(sys.argv[1]))' \
  "$FACTORY_DATA_DIR/admin-password" "${compose[@]}"
docker run --rm --network none -i --entrypoint /opt/factory/.venv/bin/python \
  "$("${compose[@]}" images -q worker | head -1)" - < tests/native/codex_receipt.py
# Agent sessions read attachments as this user. The shell stations run as root.
for user in 1000 0; do
  docker run --rm --network none --user "$user" -e HOME=/tmp -i --entrypoint /usr/bin/python3 \
    "$("${compose[@]}" images -q worker | head -1)" - < tests/native/attachment_readers.py
done
# A builder needs the tools of a direct agent session. See ADR 0014.
bash tests/session-parity.sh "$("${compose[@]}" images -q worker | head -1)"
if [[ "${FACTORY_TEST_SESSIONS:-0}" == 1 ]]; then
  # The agent builds the project's stack, opens it in Chromium and leaves nothing behind.
  FACTORY_SESSION_IMAGE="$("${compose[@]}" images -q worker | head -1)" PYTHONPATH=. \
    uv run -q --no-project --python 3.12 --with-requirements requirements-dev.txt \
    python -m pytest -q tests/native/test_agent_session_live.py tests/native/test_image_cache_live.py -k "compose or reads_events or image_cache"
fi
worker=("${compose[@]}" exec -T worker .venv/bin/python)
"${worker[@]}" scripts/install-windmill-native.py --workspace gate-test --data /factory-data \
  --base-url http://windmill:8000 --password-file /factory-data/admin-password
"${worker[@]}" tests/native/read_answers.py
"${worker[@]}" tests/native/disk_limit_live.py
"${worker[@]}" tests/native/claude_signin.py
"${worker[@]}" tests/native/gate_resume.py
"${worker[@]}" tests/native/tool_gate_live.py

# Run separately when Docker supports isolated IPv6 bridges and outbound HTTPS.
if [[ "${FACTORY_TEST_SANDBOX:-0}" == 1 || "${FACTORY_TEST_ENGINES:-0}" == 1 || "${FACTORY_TEST_SESSIONS:-0}" == 1 ]]; then
  "${host[@]}" python3 -I scripts/sandbox-runner.py "$FACTORY_DATA_DIR/sandbox-queue" "$("${compose[@]}" images -q worker | head -1)" --workers "$("${compose[@]}" ps -q worker)" &
  runner=$!
  if [[ "${FACTORY_TEST_SANDBOX:-0}" == 1 ]]; then "${worker[@]}" tests/native/sandbox_order.py; fi
  if [[ "${FACTORY_TEST_ENGINES:-0}" == 1 ]]; then "${worker[@]}" tests/native/engine_order.py; fi
  if [[ "${FACTORY_TEST_SESSIONS:-0}" == 1 ]]; then
    # Session containers use the default bridge. Give the scripted model and this worker a place on it.
    container=$("${compose[@]}" ps -q worker)
    model=$(docker create --entrypoint python3 "$("${compose[@]}" images -q worker | head -1)" -I /tmp/model.py)
    docker cp tests/native/session_model.py "$model:/tmp/model.py"
    docker start "$model"
    address=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$model")
    docker network connect bridge "$container"
    "${worker[@]}" tests/native/session_order.py "http://$address:8080/v1"
    docker network disconnect bridge "$container"
  fi
fi

# A new work container has no access to the first worker's scratch directory.
"${worker[@]}" tests/native/plan_gate.py prepare
"${compose[@]}" up -d --force-recreate --no-deps --no-build worker
"${worker[@]}" tests/native/plan_gate.py resume

"${worker[@]}" tests/native/plan_gate.py direct
