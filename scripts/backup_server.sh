#!/usr/bin/env bash
# Safe online backup of PostgreSQL/PostGIS and Control SQLite databases on the server.
# Keeps the last 14 days of backups in BACKUP_DIR (default: /home/miner3/zentryx-backups).
set -euo pipefail

PROJECT_DIR="${ZENTRYX_DIR:-/home/miner3/zentryx}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/zentryx-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

mkdir -p "$BACKUP_DIR"
cd "$PROJECT_DIR"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PG_USER="${POSTGRES_USER:-zentryx}"
PG_DB="${POSTGRES_DB:-zentryx}"
PG_OUT="$BACKUP_DIR/zentryx_db_${STAMP}.sql.gz"
CONTROL_OUT="$BACKUP_DIR/zentryx_control_${STAMP}.sqlite3"

echo "[backup] Dumping PostgreSQL ($PG_DB) -> $PG_OUT"
docker compose exec -T db pg_dump -U "$PG_USER" "$PG_DB" | gzip -9 > "$PG_OUT"

echo "[backup] Snapshotting Control SQLite -> $CONTROL_OUT"
docker compose exec -T api python -c "
import os, sqlite3, sys
src_path = os.getenv('CONTROL_DB', '/data/control/control.sqlite3')
if not os.path.exists(src_path):
    sys.exit(0)
tmp_path = '/tmp/control_backup.sqlite3'
with sqlite3.connect(src_path, timeout=15) as src, sqlite3.connect(tmp_path) as dst:
    src.backup(dst)
with open(tmp_path, 'rb') as fh:
    sys.stdout.buffer.write(fh.read())
os.remove(tmp_path)
" > "$CONTROL_OUT"

if [[ ! -s "$CONTROL_OUT" ]]; then
  rm -f "$CONTROL_OUT"
  echo "[backup] Control SQLite not initialized yet; skipped."
fi

find "$BACKUP_DIR" -type f \( -name 'zentryx_db_*.sql.gz' -o -name 'zentryx_control_*.sqlite3' \) \
  -mtime +"$RETENTION_DAYS" -delete

echo "[backup] Completed OK at $STAMP"
ls -lh "$BACKUP_DIR" | tail -n 6
