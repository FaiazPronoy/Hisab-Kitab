#!/bin/sh
# Back up the database (pg_dump, custom format) and the uploaded files.
# Usage: scripts/backup.sh [compose file] [env file]
#   scripts/backup.sh                                   the local docker-compose.yml
#   scripts/backup.sh docker-compose.prod.yml .env.production
# Writes backups/<UTC time>/db.dump and files.tar.gz, and keeps the last 14.
set -eu
FILE="${1:-docker-compose.yml}"
ENVF="${2:-}"
DC="docker compose -f $FILE"
[ -n "$ENVF" ] && DC="$DC --env-file $ENVF"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="backups/$STAMP"
mkdir -p "$OUT"

# the database user and name come from the postgres container's own environment
$DC exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom --no-owner' > "$OUT/db.dump"
# the uploaded files, read through the api container that mounts the storage volume
$DC exec -T api sh -c 'tar -czf - -C /data storage' > "$OUT/files.tar.gz"

for f in "$OUT/db.dump" "$OUT/files.tar.gz"; do
  [ -s "$f" ] || { echo "backup failed: $f is empty" >&2; exit 1; }
done
( cd "$OUT" && sha256sum db.dump files.tar.gz > SHA256SUMS )
echo "backup written to $OUT"

# keep the newest 14
ls -1d backups/*/ 2>/dev/null | sort | head -n -14 | while read -r old; do rm -r -- "$old"; done
