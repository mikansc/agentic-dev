#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/penpot"
COMPOSE="$DIR/docker-compose.yaml"
VERSION="${PENPOT_VERSION:-}"

mkdir -p "$DIR"

if [ ! -f "$COMPOSE" ]; then
  echo "Baixando docker-compose oficial do Penpot…"
  curl -fsSL -o "$COMPOSE" https://raw.githubusercontent.com/penpot/penpot/main/docker/images/docker-compose.yaml
fi

cd "$DIR"
if [ -n "$VERSION" ]; then
  export PENPOT_VERSION="$VERSION"
fi
docker compose -p penpot -f docker-compose.yaml up -d

echo
echo "Penpot no ar em http://localhost:9001"
echo "Crie um perfil em /#/register e abra um arquivo novo para receber a biblioteca."
