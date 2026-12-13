#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."

instance="${ENGINE_SEARCH_INSTANCE:-}"
if [[ -n "$instance" && ! "$instance" =~ ^[a-z][a-z0-9-]*$ ]]; then
  printf 'ENGINE_SEARCH_INSTANCE benötigt Kleinbuchstaben, Ziffern oder Bindestriche.\n' >&2
  exit 2
fi
project="factory-engine-search${instance:+-$instance}"
local_dir=".local/engine-search${instance:+-$instance}"
export ENGINE_SEARCH_LOCAL_DIR="$PWD/$local_dir"
export FACTORY_DATA_DIR="$PWD/$local_dir/data"
export ENGINE_SEARCH_UID="$(id -u)" ENGINE_SEARCH_GID="$(id -g)"
export PYTHONDONTWRITEBYTECODE=1
unset POSTGRES_PASSWORD
mkdir -p "$FACTORY_DATA_DIR/experiment-test"

python3 - "$local_dir/compose.env" <<'PY'
import secrets
import sys
from pathlib import Path

path = Path(sys.argv[1])
try:
    with path.open("x") as file:
        file.write("POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) + "\n")
except FileExistsError:
    pass
PY

compose=(docker compose --project-name "$project" --env-file "$local_dir/compose.env"
  -f compose.yaml -f demos/engine-search/compose.yaml)
workspace=factory-engine-search
build=(--build)
if [[ "${ENGINE_SEARCH_PREBUILT:-0}" == 1 ]]; then
  build=(--no-build --pull never)
fi

worker() {
  "${compose[@]}" exec -T -e WM_BASE_URL=http://windmill:8000 worker .venv/bin/python "$@"
}

links() {
  python3 - "$local_dir/data/links.json" <<'PY'
import json
import os
import sys
from pathlib import Path

base = "http://127.0.0.1:" + os.environ.get("ENGINE_SEARCH_PORT", "18863")
paths = json.loads(Path(sys.argv[1]).read_text())["paths"]
print("Factory Hub:", base + "/")
for name, path in paths.items():
    print(name + ":", base + path)
PY
}

case "${1:-}" in
  seed)
    if ! mkdir "$local_dir/seed.lock"; then
      printf 'Eine Demo wird bereits erzeugt.\n' >&2
      exit 1
    fi
    trap 'rmdir "$local_dir/seed.lock"' EXIT
    "${compose[@]}" up -d "${build[@]}" db windmill worker control
    PYTHONPATH=scripts python3 -c \
      'from compose_admin import bootstrap; from pathlib import Path; import sys; bootstrap(sys.argv[2:], Path(sys.argv[1]))' \
      "$FACTORY_DATA_DIR/windmill-admin-password" "${compose[@]}"
    worker scripts/install-windmill-native.py --workspace "$workspace" --data /factory-data \
      --password-file /factory-data/windmill-admin-password
    "${compose[@]}" exec -T worker chown "$ENGINE_SEARCH_UID:$ENGINE_SEARCH_GID" /factory-data/native-ui-token
    # The proxy loads the Windmill action catalog at startup.
    "${compose[@]}" up -d "${build[@]}" --no-deps --force-recreate ui
    worker -B demos/engine-search/seed.py
    "${compose[@]}" exec -T worker chown "$ENGINE_SEARCH_UID:$ENGINE_SEARCH_GID" \
      /factory-data/links.json /factory-data/experiment-test/experiment.json
    links
    ;;
  links) links;;
  browser)
    node demos/engine-search/browser.cjs
    ;;
  experiment-test)
    export EXPERIMENT_DEMO_DIR="$FACTORY_DATA_DIR/experiment-test"
    export EXPERIMENT_DEMO_URL="http://127.0.0.1:${ENGINE_SEARCH_PORT:-18863}"
    node tests/experiment-browser.cjs
    worker -B tests/native/verify_experiment_demo.py --data /factory-data --output /factory-data/experiment-test
    ;;
  stop) "${compose[@]}" stop;;
  *) printf 'Verwendung: %s {seed|links|browser|experiment-test|stop}\n' "$0" >&2; exit 2;;
esac
