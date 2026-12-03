#!/bin/sh
# Back up the production database to backups/ in a dated file, and delete backups older than
# KEEP_DAYS (default 14). Run from the repository root:  sh deploy/compose/backup.sh
# Restore with deploy/compose/restore.sh (docs/RUNBOOK.md, "Restore the database").
# Copy the backups/ folder off the server as well: a backup on the same disk does not survive a lost VM.
set -eu

COMPOSE="docker compose -f deploy/compose/docker-compose.prod.yml"
BACKUP_DIR="${BACKUP_DIR:-backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/graduation_mis-$(date -u +%Y%m%dT%H%M%SZ).dump"

# -Fc: Postgres custom format (compressed; pg_restore can restore it selectively).
# Write to a temporary name first so a failed dump never looks like a good backup.
$COMPOSE exec -T db pg_dump -U graduation_mis -d graduation_mis -Fc > "$file.partial"
mv "$file.partial" "$file"
echo "Backup written: $file ($(wc -c < "$file") bytes)"

find "$BACKUP_DIR" -name 'graduation_mis-*.dump' -mtime +"$KEEP_DAYS" -print -delete
