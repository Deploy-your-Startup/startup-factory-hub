# Back up and restore the Hub

The Compose service `backup` saves the Hub once a day and keeps the seven newest backups.
It starts with the Hub and catches up after the computer was asleep. Each backup holds the
database and the Factory data directory, including accounts and access keys. Keep it private.

## Choose where backups go

The default is `.local/backups` next to `compose.yaml`. That protects against a broken upgrade
or a deleted volume, not against a lost disk. Set `FACTORY_BACKUP_DIR` in `.local/compose.env`
to a folder on another disk. `FACTORY_BACKUP_KEEP` changes how many backups stay.

## Check and run

`docker compose --env-file .local/compose.env ps backup` shows `unhealthy` when the newest backup
is older than 30 hours. Make one now, for example before an upgrade:

```sh
docker compose --env-file .local/compose.env exec backup bash /backup.sh once
```

## What is left out

Downloads, caches and the checkouts of finished station visits. Git holds their result. The
checkout of a visit that can still continue is saved. Work that a station does after the
backup is lost. Start a new attempt for an order that was running.

## Restore

Stop the old Hub first. Two Hubs with the same data would both continue open orders.
Clone the Hub version that made the backup into a new folder and run there:

```sh
mkdir -p -m 700 .local/compose
printf 'POSTGRES_PASSWORD=%s\nFACTORY_DATA_DIR=%s\nFACTORY_BACKUP_DIR=%s\n' \
  "$(openssl rand -hex 32)" "$PWD/.local/compose" /path/to/backups > .local/compose.env
chmod 600 .local/compose.env
docker compose --env-file .local/compose.env up -d --wait db
docker compose --env-file .local/compose.env run --rm -v "$PWD/.local/compose:/restore" backup \
  bash /backup.sh restore hub-20261223T074740Z
python3 scripts/start-compose.py
```

Use another project name with `COMPOSE_PROJECT_NAME` when the old database volume still exists.
Restore refuses to overwrite files or an existing database.
`bash scripts/test-backup.sh` checks backup and restore with synthetic data.
