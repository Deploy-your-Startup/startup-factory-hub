"""Resource capacity is configured on persistent workers, never on Factory jobs."""
raise SystemExit('RAM is set on the Windmill worker: FACTORY_WORKER_MEMORY=8g in .local/compose.env, then docker compose --env-file .local/compose.env up -d worker. Finish running jobs first; with a local start, the resources of the host instance apply.')
