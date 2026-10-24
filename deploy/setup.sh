#!/usr/bin/env bash
# Interactive generator for deploy/.env (domain, DB password, web login).
set -euo pipefail
cd "$(dirname "$0")"

if [[ -f .env ]]; then
  read -rp ".env already exists. Overwrite? [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]] || exit 0
fi

read -rp "Domain pointing to this server (e.g. agentic.duckdns.org): " domain
read -rp "Web login user [admin]: " user
user=${user:-admin}
read -rsp "Web login password: " password; echo
[[ -n "$password" ]] || { echo "Password cannot be empty" >&2; exit 1; }

hash=$(docker run --rm caddy:2.10-alpine caddy hash-password --plaintext "$password")
# Keep the existing DB password: the Postgres volume was initialized with it.
db_password=$( [[ -f .env ]] && sed -n 's/^POSTGRES_PASSWORD=//p' .env || true )
db_password=${db_password:-$(openssl rand -hex 24)}

umask 077
cat > .env <<ENV
SITE_ADDRESS=${domain}
PUBLIC_URL=https://${domain}
POSTGRES_PASSWORD=${db_password}
BASIC_AUTH_USER=${user}
BASIC_AUTH_HASH=${hash//\$/\$\$}
ENV

echo "Wrote deploy/.env. Next: docker compose up -d --build"
