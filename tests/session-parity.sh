#!/bin/bash
# Check without a model that a builder's container has the tools of a direct agent session.
# Usage: tests/session-parity.sh <worker image>
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:?Usage: tests/session-parity.sh <worker image>}
python=(uv run -q --no-project --python 3.12 --with-requirements requirements.txt python)
temporary=$(mktemp -d)
name=factory-session-parity-$$
cleanup() { docker rm -f -v "$name" >/dev/null 2>&1 || true; docker volume rm "factory-cache-$cache" >/dev/null 2>&1 || true; rm -rf "$temporary"; }
cache=$(printf '%024x' $$)
trap cleanup EXIT

# GIVEN a checkout with nested folders, packed like a real visit
git init -q "$temporary/repo"
mkdir -p "$temporary/repo/backend/app"
echo 'print("ok")' > "$temporary/repo/backend/app/main.py"
git -C "$temporary/repo" add .
git -C "$temporary/repo" -c user.name=Test -c user.email=test@localhost commit -qm start
cat > "$temporary/probe.sh" <<'PROBE'
set -euo pipefail
for tool in docker git rg jq curl python3 node npm uv mise psql pg_virtualenv chromium ffmpeg pdftotext document-python claude codex; do
  command -v "$tool" >/dev/null || { echo "Missing: $tool"; exit 1; }
done
test "$(id -u)" = 1000
# Files can be changed, replaced and added in every folder.
echo changed > backend/app/main.py && echo new > backend/app/new.py && mkdir -p backend/app/deep && mv backend/app/new.py backend/app/deep/
# A private database accepts every character.
pg_virtualenv -t bash -euc 'createdb parity; test "$(psql -At parity -c "show server_encoding")" = UTF8' >/dev/null 2>&1 || { echo "Database failed"; exit 1; }
# A local application stays open and a screenshot can be taken.
python3 -m http.server 8123 >/dev/null 2>&1 &
sleep 1
node -e "const {chromium}=require('/usr/local/lib/node_modules/playwright-core');(async()=>{const b=await chromium.launch({executablePath:'/usr/bin/chromium'});const p=await b.newPage({viewport:{width:390,height:800}});await p.goto('http://127.0.0.1:8123');await p.screenshot({path:'/tmp/page.png'});await b.close()})().catch(e=>{console.error(e);process.exit(1)})"
test -s /tmp/page.png
echo "Session tools are complete."
PROBE

# WHEN the container starts with the options of the host runner
lines=$("${python[@]}" - "$temporary" "$image" "$cache" <<'PY'
import sys
from pathlib import Path

sys.path[:0] = [".", "scripts"]
import agent_sessions
from windmill_factory import agent_session

folder, image, cache = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
agent_session.pack(folder / "input.tar", folder / "repo", {"probe.sh": (folder / "probe.sh").read_bytes()}, None)
_, options = agent_sessions.options({"memory_mb": 4096, "cache": cache}, image)
print("\n".join(options))
PY
)
options=()
while IFS= read -r option; do options+=("$option"); done <<< "$lines"
# The driver starts through Python, which passes its UTF-8 locale on to every command.
docker create --name "$name" "${options[@]}" "$image" -I -c 'import subprocess, sys; sys.exit(subprocess.run(["bash", "/session/probe.sh"]).returncode)' >/dev/null
docker cp - "$name:/" < "$temporary/input.tar"

# THEN every tool works as the unprivileged user
docker start --attach "$name"
