#!/usr/bin/env bash
# Back up and restore the Hub database and Factory data. Runs in the Compose service "backup".
# Usage: backup.sh loop | once | healthy | restore NAME
set -euo pipefail
umask 077
backups=${BACKUPS:-/backups}
data=${DATA:-/factory-data}
keep=${FACTORY_BACKUP_KEEP:-7}
export PGHOST=${PGHOST:-db} PGUSER=${PGUSER:-postgres} PGDATABASE=${PGDATABASE:-windmill}

excluded() {
  # These folders are downloaded or cloned again on demand.
  printf '%s\n' ./sandbox-queue ./worker-home/.cache ./worker-home/.npm/_cacache ./deps
  # Git holds the result of a finished visit. Keep the checkout of a visit that can still continue.
  local active visit folder
  active=$(psql -XAtqc "SELECT value->>'step' FROM resource WHERE path LIKE 'f/factory/state\_runs\_%'
    AND value->>'state' NOT IN ('stopped', 'completed') AND value->>'step' IS NOT NULL") || return 1
  for visit in "$data"/jobs/*/; do
    visit=$(basename "$visit")
    if grep -qxF -- "$visit" <<< "$active"; then continue; fi
    for folder in "$data/jobs/$visit"/{repo,candidate,interrupted-*}; do printf '%s\n' ".${folder#"$data"}"; done
  done
}

# A subshell, so an interrupted attempt always removes its partial folder.
once() (
  status=0
  name=hub-$(date -u +%Y%m%dT%H%M%SZ)
  partial=$backups/.partial-$name
  mkdir "$partial"
  trap 'rm -rf "$partial"' EXIT
  # Database first: every commit it names is then already in the files copied afterwards.
  pg_dumpall --roles-only --no-role-passwords > "$partial/roles.sql" || exit 1
  pg_dump -Fc -Z zstd:3 -f "$partial/windmill.dump" || exit 1
  excluded > "$partial/excluded" || exit 1
  # Literal names let tar look up thousands of exclusions quickly.
  # Orders keep writing. GNU tar reports a file that changed while it was read as 1.
  tar -C "$data" --anchored --no-wildcards --exclude-from="$partial/excluded" -cf "$partial/data.tar.zst" \
    -I 'zstd -3 -T2' . || status=$?
  if ((status > 1)); then exit 1; fi
  # Read both archives completely before older backups may go.
  pg_restore -f /dev/null "$partial/windmill.dump" || exit 1
  zstd -tq "$partial/data.tar.zst" || exit 1
  (cd "$partial" && sha256sum roles.sql windmill.dump data.tar.zst > SHA256SUMS) || exit 1
  mv "$partial" "$backups/$name" || exit 1
  find "$backups" -maxdepth 1 -type d -name 'hub-*' | sort -r | tail -n +"$((keep + 1))" | xargs -r rm -rf
  echo "Backup $name: $(du -sh "$backups/$name" | cut -f1)"
)

recent() { [[ -n $(find "$backups" -maxdepth 1 -name 'hub-*' -mmin "-$1" -print -quit) ]]; }

restore() {
  # The Factory data mount is read-only. Mount the new, empty data folder here instead.
  local source=$backups/$1 data=/restore
  if [[ ! -w $data ]]; then echo "Mount the new data folder at /restore." >&2; exit 1; fi
  (cd "$source" && sha256sum --quiet -c SHA256SUMS)
  if [[ -n $(ls -A "$data") ]]; then echo "Restore needs an empty data folder." >&2; exit 1; fi
  if [[ $(psql -XAtqc "SELECT count(*) FROM pg_tables WHERE schemaname='public'") != 0 ]]; then
    echo "Restore needs an empty database. Do not start Windmill first." >&2; exit 1
  fi
  # The new server already has the postgres role and keeps its own password.
  grep -vE '^(CREATE|ALTER) ROLE postgres\b' "$source/roles.sql" | psql -Xq -v ON_ERROR_STOP=1 > /dev/null
  pg_restore --exit-on-error --single-transaction -d "$PGDATABASE" "$source/windmill.dump"
  # -P creates links at once. Docker Desktop folders break tar's delayed links. The checksum proves the origin.
  tar -C "$data" -I zstd -xpPf "$source/data.tar.zst"
  echo "Restored $1. Start the Hub now."
}

case ${1:-} in
  loop)
    rm -rf "$backups"/.partial-*
    while true; do
      # Short checks also catch up after the computer was asleep.
      if ! recent 1440 && ! once; then echo "Backup failed. Next attempt in one hour." >&2; sleep 3300; fi
      sleep 300
    done ;;
  once) once ;;
  healthy) recent 1800 ;;
  restore) restore "${2:?Name a backup folder}" ;;
  *) sed -n '3p' "$0" >&2; exit 2 ;;
esac
