#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/penpot"
COMPOSE="$DIR/docker-compose.yaml"

if [ ! -f "$COMPOSE" ]; then
  echo "Nada para parar: $COMPOSE não existe."
  exit 0
fi

docker compose -p penpot -f "$COMPOSE" down
echo "Penpot parado."
