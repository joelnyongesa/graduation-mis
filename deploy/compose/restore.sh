#!/bin/sh
# Restore the production database from a backup made by backup.sh. Replaces ALL current data.
# Run from the repository root:  sh deploy/compose/restore.sh backups/graduation_mis-<time>.dump
# Steps: stop the app (so nothing writes during the restore), restore, start the app again.
set -eu

COMPOSE="docker compose -f deploy/compose/docker-compose.prod.yml"

if [ $# -ne 1 ] || [ ! -f "$1" ]; then
    echo "Usage: sh deploy/compose/restore.sh <backup file>" >&2
    exit 2
fi

printf 'This replaces every row in the database with the contents of %s. Type "restore" to go on: ' "$1"
read -r answer
if [ "$answer" != "restore" ]; then
    echo "Stopped; nothing changed."
    exit 1
fi

$COMPOSE stop proxy app
# --clean --if-exists: drop each object before re-creating it. --no-owner: objects belong to the
# connecting user. --single-transaction: all or nothing.
$COMPOSE exec -T db pg_restore -U graduation_mis -d graduation_mis \
    --clean --if-exists --no-owner --single-transaction < "$1"
$COMPOSE up -d
echo "Restored from $1. Check: curl -fsS https://<site>/healthz"
