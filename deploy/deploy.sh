#!/usr/bin/env bash
# Deploy and run the MHEWS impact database with Docker (PostgreSQL + Django + nginx).
#
#   ./deploy/deploy.sh                 Start everything. Database first; if it is empty the
#                                      newest backup in deploy/backups/ is restored into it.
#   ./deploy/deploy.sh restore [NAME]  Replace the database and media with a backup
#                                      (newest if NAME is not given). Asks before overwriting.
#   ./deploy/deploy.sh backup          Back up the production database and media into
#                                      deploy/backups/<date_time>_prod/
#   ./deploy/deploy.sh status          Show the containers
#   ./deploy/deploy.sh logs [service]  Follow logs (web, db or nginx)
#   ./deploy/deploy.sh manage ARGS     Run a Django management command, e.g.
#                                        ./deploy/deploy.sh manage createsuperuser
#                                        ./deploy/deploy.sh manage drf_create_token api
#   ./deploy/deploy.sh down            Stop everything (data is kept)
#
# Settings live in deploy/.env (created from .env.example on the first run).
# Add -y after the command to skip the confirmation prompt on restore.

set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$DEPLOY_DIR/.env"
BACKUP_DIR="$DEPLOY_DIR/backups"

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }
env_get() { grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e "s/^['\"]//" -e "s/['\"]$//"; }
random_hex() { od -An -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }

# ---- Docker Compose (plugin or standalone) ----
if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  die "Docker Compose is not installed"
fi
dc() { "${COMPOSE[@]}" --project-directory "$DEPLOY_DIR" -f "$DEPLOY_DIR/docker-compose.yml" --env-file "$ENV_FILE" "$@"; }

# ---- deploy/.env ----
ensure_env() {
  if [ ! -f "$ENV_FILE" ]; then
    cp "$DEPLOY_DIR/.env.example" "$ENV_FILE"
    # Hex secrets: no characters that Docker Compose or the shell would treat specially
    sed -i.bak -e "s/^SECRET_KEY=.*/SECRET_KEY=$(random_hex 40)/" \
               -e "s/^DB_PASSWORD=.*/DB_PASSWORD=$(random_hex 24)/" "$ENV_FILE"
    rm -f "$ENV_FILE.bak"
    chmod 600 "$ENV_FILE"
    info "Created deploy/.env with a new SECRET_KEY and database password."
    echo "    Check it (host name, URL_PREFIX, HTTP_PORT), then run again:"
    echo "      nano $ENV_FILE"
    echo "      $0"
    exit 0
  fi
  for key in SECRET_KEY DB_NAME DB_USER DB_PASSWORD ALLOWED_HOSTS; do
    [ -n "$(env_get "$key")" ] || die "$key is empty in deploy/.env"
  done
  [ "$(env_get SECRET_KEY)" != "change-me" ] || die "Set SECRET_KEY in deploy/.env"
  [ "$(env_get DB_PASSWORD)" != "change-me" ] || die "Set DB_PASSWORD in deploy/.env"
  DB_NAME="$(env_get DB_NAME)"; DB_USER="$(env_get DB_USER)"
}

# ---- Database helpers ----
psql_db() { dc exec -T db psql -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$1" -tAc "$2"; }

start_db() {
  info "Starting the database ..."
  dc up -d db
  for _ in $(seq 1 60); do
    if dc exec -T db pg_isready -U "$DB_USER" -d "$DB_NAME" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  die "The database did not become ready. See: $0 logs db"
}

db_is_empty() { [ "$(psql_db "$DB_NAME" "select to_regclass('public.django_migrations') is null")" = "t" ]; }

latest_backup() {   # name of the newest backup folder (folders are named by date, so sorting works)
  local f
  f="$(find "$BACKUP_DIR" -mindepth 2 -maxdepth 2 -name mhews_db.dump 2>/dev/null | sort | tail -n 1)"
  if [ -n "$f" ]; then basename "$(dirname "$f")"; fi
  return 0
}

restore_backup() {   # restore_backup NAME
  local name="$1" dir="$BACKUP_DIR/$1"
  [ -f "$dir/mhews_db.dump" ] || die "No backup called '$name' in deploy/backups/"
  info "Restoring database from backup $name ..."
  psql_db postgres "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$DB_NAME' and pid <> pg_backend_pid()" >/dev/null
  psql_db postgres "drop database if exists \"$DB_NAME\"" >/dev/null
  psql_db postgres "create database \"$DB_NAME\" owner \"$DB_USER\"" >/dev/null
  dc exec -T db pg_restore --no-owner --no-acl --exit-on-error -U "$DB_USER" -d "$DB_NAME" "/backups/$name/mhews_db.dump"
  if [ -f "$dir/media.tar.gz" ]; then
    info "Restoring media files ..."
    dc run --rm --no-deps -T --entrypoint sh web -c \
      "find /app/media -mindepth 1 -delete && tar -xzf '/backups/$name/media.tar.gz' -C /app/media"
  fi
  info "Restored backup $name."
}

start_app() {
  info "Building and starting Django and nginx ..."
  dc up -d --build web nginx
  local port host code=""
  port="$(env_get HTTP_PORT)"; port="${port:-8087}"
  local prefix; prefix="$(env_get URL_PREFIX)"
  host="$(env_get ALLOWED_HOSTS | cut -d, -f1 | tr -d ' ')"
  info "Waiting for the site to answer on port $port ..."
  for _ in $(seq 1 60); do
    code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: $host" "http://127.0.0.1:$port/admin/login/" || true)"
    [ "$code" = "200" ] && break
    sleep 2
  done
  if [ "$code" = "200" ]; then
    info "Running on 127.0.0.1:$port. Public address (through the server's nginx): https://$host$prefix/admin/  and  $prefix/api/"
  else
    warn "The site did not answer with 200 (last: ${code:-none}). See: $0 logs web"
  fi
}

confirm() {
  [ "${ASSUME_YES:-0}" = 1 ] && return 0
  read -r -p "$1 [y/N] " reply
  [[ "$reply" =~ ^[Yy]$ ]]
}

# ---- Commands ----
cmd="${1:-up}"; shift || true
ARGS=()
for a in "$@"; do if [ "$a" = "-y" ]; then ASSUME_YES=1; else ARGS+=("$a"); fi; done
set -- "${ARGS[@]+"${ARGS[@]}"}"

case "$cmd" in
  up|deploy|start)
    ensure_env
    start_db
    if db_is_empty; then
      name="$(latest_backup)"
      if [ -n "$name" ]; then
        info "The database is empty: restoring the newest backup ($name)."
        dc build web
        restore_backup "$name"
      else
        warn "The database is empty and there is no backup in deploy/backups/; starting with a fresh database."
        warn "Create an admin login afterwards: $0 manage createsuperuser"
      fi
    else
      info "The database already has data; leaving it as it is."
    fi
    start_app
    ;;

  restore)
    ensure_env
    name="${1:-$(latest_backup)}"
    [ -n "$name" ] || die "No backups in deploy/backups/"
    confirm "Replace the '$DB_NAME' database and all media with backup '$name'? Current data will be lost." || die "Cancelled"
    start_db
    dc stop web >/dev/null 2>&1 || true
    dc build web
    restore_backup "$name"
    start_app
    ;;

  backup)
    ensure_env
    start_db
    stamp="$(date -u +%Y-%m-%d_%H%M%S)_prod"
    out="$BACKUP_DIR/$stamp"
    mkdir -p "$out"
    info "Backing up the database ..."
    dc exec -T db pg_dump --format=custom --no-owner --no-acl --exclude-table-data=django_session \
      -U "$DB_USER" -d "$DB_NAME" > "$out/mhews_db.dump"
    info "Backing up media ..."
    dc run --rm --no-deps -T --entrypoint sh web -c "tar -czf - -C /app/media ." > "$out/media.tar.gz"
    printf 'Created:  %s UTC\nSource:   production database %s\nRestore:  ./deploy/deploy.sh restore %s\n' \
      "$(date -u '+%Y-%m-%d %H:%M:%S')" "$DB_NAME" "$stamp" > "$out/info.txt"
    info "Backup saved in deploy/backups/$stamp"
    du -sh "$out"/* | sed 's#'"$out"'/#  #'
    ;;

  status|ps) ensure_env; dc ps ;;
  logs)      ensure_env; dc logs -f --tail=200 "$@" ;;
  manage)    ensure_env; dc exec web python manage.py "$@" ;;
  down|stop) ensure_env; dc down; info "Stopped. Data is kept in the Docker volumes." ;;
  *) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
