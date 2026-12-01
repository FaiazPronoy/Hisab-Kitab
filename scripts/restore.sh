#!/bin/sh
# Restore a backup made by scripts/backup.sh into a database.
# Usage: scripts/restore.sh <backup folder> [target database] [compose file] [env file]
# With a target database other than the live one, it restores into that new
# database and leaves the live one alone; that is how a restore is tested.
# Restoring over the live database is refused unless FORCE_LIVE=1 is set.
set -eu
DIR="${1:?usage: scripts/restore.sh <backup folder> [target database] [compose file] [env file]}"
TARGET="${2:-hisab_restore_check}"
FILE="${3:-docker-compose.yml}"
ENVF="${4:-}"
case "$TARGET" in *[!A-Za-z0-9_]*) echo "the database name may hold letters, digits and _ only" >&2; exit 1 ;; esac
DC="docker compose -f $FILE"
[ -n "$ENVF" ] && DC="$DC --env-file $ENVF"

( cd "$DIR" && sha256sum -c SHA256SUMS ) || { echo "checksums do not match; not restoring" >&2; exit 1; }
LIVE="$($DC exec -T postgres sh -c 'printf %s "$POSTGRES_DB"')"
if [ "$TARGET" = "$LIVE" ] && [ "${FORCE_LIVE:-0}" != "1" ]; then
  echo "refusing to restore over the live database $LIVE; set FORCE_LIVE=1 after stopping api and worker" >&2
  exit 1
fi

$DC exec -T postgres sh -c "dropdb -U \"\$POSTGRES_USER\" --if-exists \"$TARGET\" && createdb -U \"\$POSTGRES_USER\" \"$TARGET\""
$DC exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"$TARGET\" -c 'CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;'" > /dev/null
$DC exec -T postgres sh -c "pg_restore -U \"\$POSTGRES_USER\" -d \"$TARGET\" --no-owner --exit-on-error" < "$DIR/db.dump"

# a quick check that the copy holds what the backup held
$DC exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"$TARGET\" -At -c \"SELECT 'documents', count(*)::text FROM documents UNION ALL SELECT 'invoices', count(*)::text FROM invoices UNION ALL SELECT 'payment_events', count(*)::text FROM payment_events UNION ALL SELECT 'schema', version_num FROM alembic_version\""
echo "restored $DIR into database $TARGET"
echo "files: to put the uploads back, run: $DC exec -T api sh -c 'tar -xzf - -C /data' < $DIR/files.tar.gz"
