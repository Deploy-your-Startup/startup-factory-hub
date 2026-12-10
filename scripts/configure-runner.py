"""Resource capacity is configured on persistent workers, never on Factory jobs."""
raise SystemExit('RAM wird am Windmill-Worker eingestellt: FACTORY_WORKER_MEMORY=8g in .local/compose.env, danach docker compose --env-file .local/compose.env up -d worker. Laufende Jobs vorher abschließen; beim lokalen Start gelten die Ressourcen der Host-Instanz.')
