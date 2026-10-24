#!/usr/bin/env bash
# Daily-cron friendly PostgreSQL dump; keeps the last 14 dumps in deploy/backups/.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p backups
docker compose exec -T postgres pg_dump -U agentic -d agentic_dev --format=custom > "backups/agentic_dev-$(date +%Y%m%d-%H%M%S).dump"
ls -1t backups/*.dump | tail -n +15 | xargs -r rm --
