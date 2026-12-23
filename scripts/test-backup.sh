#!/usr/bin/env bash
# Back up a synthetic Hub, restore it into an empty one and check the refusals. Needs only Docker.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local
work=$(mktemp -d "$PWD/.local/backup-test.XXXXXXXX")
mkdir "$work/data" "$work/restored" "$work/backups"
export POSTGRES_PASSWORD=synthetic FACTORY_DATA_DIR="$work/data" FACTORY_BACKUP_DIR="$work/backups" FACTORY_BACKUP_KEEP=2
# Small private networks also work when Docker's default address pools are used up.
for side in 0 1; do
  printf 'networks: {default: {ipam: {config: [{subnet: 10.%d.%d.%d/28}]}}}\n' \
    $((180 + $$ % 20)) $(($$ / 20 % 256)) $((side * 16)) > "$work/network-$side.yaml"
done
source=(docker compose --project-directory "$PWD" -p "backup-source-$$" -f compose.yaml -f "$work/network-0.yaml")
target=(docker compose --project-directory "$PWD" -p "backup-target-$$" -f compose.yaml -f "$work/network-1.yaml")
cleanup() {
  "${source[@]}" run --rm --no-deps -T --entrypoint chown -v "$work:/work" backup -R "$(id -u):$(id -g)" /work || true
  "${source[@]}" down -v; "${target[@]}" down -v
  rm -rf "$work"
}
trap cleanup EXIT
fail() { echo "FAILED: $1" >&2; exit 1; }
sql() { local -n stack=$1; "${stack[@]}" exec -T db psql -XAtq -v ON_ERROR_STOP=1 -U postgres -d windmill -c "$2"; }

"${source[@]}" up -d --wait db
"${target[@]}" up -d --wait db
# GIVEN one open and one finished order, a role used by a policy, and files that can be cloned again
sql source "CREATE ROLE windmill_user; CREATE TABLE resource(path text, value jsonb);
  ALTER TABLE resource ENABLE ROW LEVEL SECURITY; CREATE POLICY p ON resource TO windmill_user USING (true);
  INSERT INTO resource VALUES ('f/factory/state_runs_a', '{\"state\":\"budget_paused\",\"step\":\"open\"}'),
    ('f/factory/state_runs_b', '{\"state\":\"completed\",\"step\":\"done\"}')"
for visit in open "done"; do
  mkdir -p "$work/data/jobs/$visit/repo" "$work/data/jobs/$visit/candidate" "$work/data/jobs/$visit/interrupted-1"
  echo "$visit" | tee "$work/data/jobs/$visit/repo/code" > "$work/data/jobs/$visit/session.json"
done
mkdir -p "$work/data/worker-home/.cache" "$work/data/repositories/x.git"
echo cached > "$work/data/worker-home/.cache/big"; echo ref > "$work/data/repositories/x.git/HEAD"
ln -s /factory-data/repositories/x.git "$work/data/jobs/open/repo/link"
echo key > "$work/data/identity-key"; chmod 600 "$work/data/identity-key"
once() { "${source[@]}" run --rm -T backup bash /backup.sh once; }
if "${source[@]}" run --rm -T backup bash /backup.sh healthy; then fail "healthy without a backup"; fi
# WHEN three backups are made THEN the two newest remain
once; sleep 1; once; sleep 1; once
[[ $(ls "$work/backups" | wc -l) -eq 2 ]] || fail "retention"
"${source[@]}" run --rm -T backup bash /backup.sh healthy || fail "not healthy after a backup"
name=$(ls "$work/backups" | tail -1)
# AND a failing dump leaves earlier backups alone
if "${source[@]}" run --rm -T -e PGPASSWORD=wrong backup bash /backup.sh once; then fail "wrong password accepted"; fi
[[ $(ls -A "$work/backups" | wc -l) -eq 2 ]] || fail "failed backup left files or removed others"

restore() { "${target[@]}" run --rm -T -v "$work/restored:/restore" backup bash /backup.sh restore "$name"; }
if "${target[@]}" run --rm -T backup bash /backup.sh restore "$name"; then fail "restored without a target folder"; fi
# WHEN the target already holds files THEN nothing is overwritten
touch "$work/restored/mine"
if restore; then fail "restored over existing files"; fi
rm "$work/restored/mine"
restore
[[ $(sql target "SELECT count(*) FROM resource") == 2 ]] || fail "rows"
[[ $(sql target "SELECT count(*) FROM pg_policies WHERE roles='{windmill_user}'") == 1 ]] || fail "policy"
cd "$work/restored"
[[ $(cat jobs/open/repo/code) == open && $(readlink jobs/open/repo/link) == /factory-data/repositories/x.git && -f jobs/done/session.json && -f repositories/x.git/HEAD ]] || fail "files"
[[ ! -e jobs/done/repo && ! -e jobs/done/candidate && ! -e jobs/done/interrupted-1 && ! -e worker-home/.cache ]] || fail "exclusions"
cd - > /dev/null
rm -rf "$work/restored" && mkdir "$work/restored"
if restore; then fail "restored over an existing database"; fi
# AND a damaged archive is refused
"${target[@]}" run --rm --no-deps -T backup bash -c "echo x >> /backups/$name/windmill.dump"
"${target[@]}" down -v; "${target[@]}" up -d --wait db
if restore; then fail "restored a damaged backup"; fi
echo "Backup and restore passed."
