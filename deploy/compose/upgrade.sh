#!/bin/sh
# Switch the VM deployment to another image version: an upgrade, or a rollback to an older version.
# Run from the repository root after building the image:  sh deploy/compose/upgrade.sh 0.10.0
#
# Same order as the Cloud Run deploy (SPEC.md §15), so the site stays up if anything fails:
#   1. back up the database;
#   2. run migrations with the NEW image while the OLD app keeps serving (a plain `up -d` would remove
#      the old app container first, and a failed migration would leave the site down);
#   3. only then switch APP_VERSION and start the new app;
#   4. if the new app is not healthy within 2 minutes, switch back to the old version.
set -eu

COMPOSE="docker compose -f deploy/compose/docker-compose.prod.yml"
ENV_FILE="deploy/compose/.env"

if [ $# -ne 1 ]; then
    echo "Usage: sh deploy/compose/upgrade.sh <image version, e.g. 0.10.0>" >&2
    exit 2
fi
new="$1"
old="$(sed -n 's/^APP_VERSION=//p' "$ENV_FILE")"

if ! docker image inspect "graduation-mis:$new" > /dev/null 2>&1; then
    echo "No image graduation-mis:$new. Build it first (docs/DEPLOYMENT.md, 1.5)." >&2
    exit 1
fi
if [ "$new" = "$old" ]; then
    echo "Already on $new; nothing to do."
    exit 0
fi
echo "Switching from $old to $new."

sh deploy/compose/backup.sh

# A variable set on the command line wins over .env, so only this one-off container uses the new image.
if ! APP_VERSION="$new" $COMPOSE run --rm --no-deps migrate; then
    echo "Migrations failed with $new. Nothing switched: $old is still serving." >&2
    exit 1
fi

set_version() {
    sed -i "s/^APP_VERSION=.*/APP_VERSION=$1/" "$ENV_FILE"
}

set_version "$new"
if $COMPOSE up -d --wait --wait-timeout 120; then
    echo "Now serving $new. Check: curl -fsS https://<site>/healthz"
    exit 0
fi

echo "$new did not become healthy; switching back to $old." >&2
$COMPOSE logs --tail 50 app >&2 || true
set_version "$old"
$COMPOSE up -d --wait --wait-timeout 120
echo "Back on $old. $new stays built but unused; see docs/RUNBOOK.md." >&2
exit 1
