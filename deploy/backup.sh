#!/usr/bin/env bash
# Back up the LOCAL development database and media into deploy/backups/<date_time>/,
# ready to commit and restore on the production server with deploy.sh.
#
#   ./deploy/backup.sh
#
# Reads the database connection from the project's .env (DB_NAME, DB_USER, ...).
# API tokens and login sessions are left out on purpose (they are credentials and
# this folder goes to git); create a new token on the server after restoring.

set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$DEPLOY_DIR")"
ENV_FILE="$PROJECT_DIR/.env"

die() { echo "Error: $*" >&2; exit 1; }
env_get() { grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e "s/^['\"]//" -e "s/['\"]$//"; }

[ -f "$ENV_FILE" ] || die "$ENV_FILE not found"
command -v pg_dump >/dev/null || die "pg_dump not found (install the PostgreSQL client tools)"

DB_NAME="$(env_get DB_NAME)"; DB_USER="$(env_get DB_USER)"; DB_PASSWORD="$(env_get DB_PASSWORD)"
DB_HOST="$(env_get DB_HOST)"; DB_PORT="$(env_get DB_PORT)"
[ -n "$DB_NAME" ] || die "DB_NAME is empty in .env"

STAMP="$(date -u +%Y-%m-%d_%H%M%S)"
OUT="$DEPLOY_DIR/backups/$STAMP"
mkdir -p "$OUT"

echo "Backing up database '$DB_NAME' ..."
PGPASSWORD="$DB_PASSWORD" pg_dump \
  --host="${DB_HOST:-localhost}" --port="${DB_PORT:-5432}" ${DB_USER:+--username="$DB_USER"} \
  --format=custom --no-owner --no-acl \
  --exclude-table-data=authtoken_token \
  --exclude-table-data=django_session \
  --file="$OUT/mhews_db.dump" "$DB_NAME"

echo "Backing up media ..."
if [ -d "$PROJECT_DIR/media" ]; then
  tar -czf "$OUT/media.tar.gz" -C "$PROJECT_DIR/media" .
else
  tar -czf "$OUT/media.tar.gz" -T /dev/null
fi

cat > "$OUT/info.txt" <<EOF
Created:  $(date -u '+%Y-%m-%d %H:%M:%S') UTC
Source:   local development database '$DB_NAME'
Database: mhews_db.dump (pg_dump custom format; API tokens and sessions not included)
Media:    media.tar.gz ($(find "$PROJECT_DIR/media" -type f 2>/dev/null | wc -l | tr -d ' ') files)
Restore:  ./deploy/deploy.sh restore $STAMP
EOF

echo
echo "Backup saved in deploy/backups/$STAMP"
du -sh "$OUT"/* | sed 's#'"$OUT"'/#  #'
