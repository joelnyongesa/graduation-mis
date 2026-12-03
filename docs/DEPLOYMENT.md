# Deployment

Two ways to run Graduation MIS in production:

| Path | For | Status |
|---|---|---|
| [1. Docker Compose on one VM](#path-1-docker-compose-on-a-single-vm) | An on-premise server run by an ICT team | **Tested** on a workstation, 3 December 2026 |
| [2. Google Cloud Run](#path-2-google-cloud-run) | The hosted demo | **Untested against real GCP** (as of 3 December 2026) |

Both run the same container image with `config.settings.production`. Every variable is described in
[CONFIGURATION.md](CONFIGURATION.md). Day-to-day operation (incidents, rollback, restore) is in
[RUNBOOK.md](RUNBOOK.md). Why the paths look like this: [ADR 0018](adr/0018-deployment-paths.md).

---

## Path 1: Docker Compose on a single VM

Four containers on one server, all in `deploy/compose/docker-compose.prod.yml`:

| Service | What it does |
|---|---|
| `proxy` | Caddy. Serves HTTPS on ports 80/443, gets and renews the certificate, forwards to `app`. |
| `app` | The Django application under gunicorn. Not reachable from outside except through `proxy`. |
| `migrate` | Runs once on every `up`, applies migrations, exits. `app` starts only if it succeeds. |
| `db` | PostgreSQL 16. Data in the `pgdata` Docker volume. No port open on the host. |

Scheduled work (nightly export, purge of old rejected submissions, database backup) runs from the
server's crontab.

### 1.1 What you need

- A Linux VM (Ubuntu 24.04 LTS or similar). Suggested starting size: 2 vCPU, 4 GB RAM, 40 GB disk.
- Docker Engine with the Compose plugin, installed from Docker's official instructions:
  <https://docs.docker.com/engine/install/>. Check with `docker compose version`.
- `git`.
- **A public domain** pointing at the server, with ports 80 and 443 open to the internet, for an
  automatic Let's Encrypt certificate. **Or**, on an intranet without a public name, Caddy's own
  certificate authority (`CADDY_TLS=tls internal`; browsers then warn until the Caddy root certificate is
  installed on client machines) — see [1.7](#17-tls-options).
- An SMTP account for password-reset emails.
- The server clock in UTC: `sudo timedatectl set-timezone UTC`.

All commands below run **from the repository root** on the server, as a user in the `docker` group.

### 1.2 First installation

```sh
# 1. Get the code at a release tag.
sudo mkdir -p /opt/graduation-mis && sudo chown "$USER" /opt/graduation-mis
git clone <repository URL> /opt/graduation-mis
cd /opt/graduation-mis
git checkout v0.9.0

# 2. Build the image. The tag (0.9.0) is what APP_VERSION selects; GIT_SHA is what /healthz reports.
docker build --build-arg GIT_SHA="$(git rev-parse HEAD)" -t graduation-mis:0.9.0 .

# 3. Create the settings file and make it readable by you only.
cp deploy/compose/.env.example deploy/compose/.env
chmod 600 deploy/compose/.env
```

Edit `deploy/compose/.env` and replace **every** value. Generate each secret separately:

```sh
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_hex(24))"         # POSTGRES_PASSWORD
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(50))"     # DJANGO_SECRET_KEY
docker run --rm python:3.12-slim python -c "import secrets; print(secrets.token_urlsafe(48))"     # EXPORT_PSEUDONYM_SECRET
```

Rules that matter:

- `APP_VERSION` matches the image tag you built (`0.9.0`).
- `POSTGRES_PASSWORD`: letters and digits only (it is placed inside a URL).
- `SITE_ADDRESS`: the host name only (`mis.example.org`), no `https://`, no port.
- `DJANGO_ALLOWED_HOSTS`: the same host name **first** (the container health check uses the first entry).
- `DJANGO_CSRF_TRUSTED_ORIGINS`: `https://` plus the host name, plus `:<port>` if `HTTPS_PORT` is not 443.
- `EXPORT_PSEUDONYM_SECRET`: at least 32 characters, and **never change it later** (it would change every
  pseudonymous key in the lakehouse). Keep a copy in the organisation's password vault.
- `DEMO_MODE=False` on any real deployment.

Start everything:

```sh
docker compose -f deploy/compose/docker-compose.prod.yml up -d
docker compose -f deploy/compose/docker-compose.prod.yml ps -a
```

Expected: `db`, `app` and `proxy` are `running` (`app` and `db` also `healthy`); `migrate` has
`Exited (0)`. Then, from any machine:

```sh
curl https://mis.example.org/healthz
# {"status": "ok", "db": "ok", "version": "<the git SHA you built>"}
```

### 1.3 First administrator and programme

```sh
docker compose -f deploy/compose/docker-compose.prod.yml run --rm --no-deps app python manage.py createsuperuser
```

The superuser is for system administration only (SPEC.md §7). Sign in at `/admin/`, create the
programme and the programme admins' memberships as described in
[CONFIGURATION.md](CONFIGURATION.md#configuring-a-new-programme); day-to-day users get a role, not
superuser rights.

For a **demo server only**: set `DEMO_MODE=True` and `DEMO_USER_PASSWORD` in `.env`, run `up -d`, then
load the synthetic demo programmes (takes a few minutes):

```sh
docker compose -f deploy/compose/docker-compose.prod.yml run --rm --no-deps app python manage.py seed_demo
```

### 1.4 Scheduled jobs (cron)

```sh
sudo mkdir -p /var/log/graduation-mis && sudo chown "$USER" /var/log/graduation-mis
crontab -e      # paste deploy/compose/crontab.example, and set REPO if the code is not in /opt/graduation-mis
```

| Time (UTC) | Job |
|---|---|
| 01:00 | `export_lakehouse`: yesterday's changes as Parquet into the `exports` volume (`EXPORT_URI=file:///app/exports`) |
| 01:30 | `purge_rejected_submissions`: deletes rejected Kobo submissions older than 90 days |
| 02:00 | `backup.sh`: `pg_dump` into `backups/`, keeps 14 days |

Run any of them by hand to check them, for example:

```sh
docker compose -f deploy/compose/docker-compose.prod.yml run --rm --no-deps app python manage.py export_lakehouse
sh deploy/compose/backup.sh
```

The exported files live in the Docker volume `graduation-mis-prod_exports`. To copy them out:

```sh
docker compose -f deploy/compose/docker-compose.prod.yml cp app:/app/exports ./exports-copy
```

**Copy `backups/` off the server** (another machine or storage) on a schedule. A backup on the same
disk does not survive the loss of the VM.

### 1.5 Upgrade to a new release

Read the release's `CHANGELOG.md` entry first; it says when a release needs anything more.

```sh
cd /opt/graduation-mis
git fetch --tags && git checkout v0.10.0
docker build --build-arg GIT_SHA="$(git rev-parse HEAD)" -t graduation-mis:0.10.0 .
sh deploy/compose/upgrade.sh 0.10.0
curl https://mis.example.org/healthz          # version is the new SHA
```

`upgrade.sh` does the same steps as the Cloud Run deploy, in the same order:

1. Backs up the database (`backup.sh`).
2. Runs the migrations with the **new** image while the **old** app keeps serving. If they fail, it stops
   there: nothing has switched and the site stays up.
3. Sets `APP_VERSION` in `deploy/compose/.env` and starts the new app.
4. If the new app is not healthy within 2 minutes, sets `APP_VERSION` back and starts the old app again.
   The site is down during those 2 minutes at most (there is one app container).

Do not upgrade by editing `APP_VERSION` and running `up -d` yourself: Compose then removes the old app
before the migrations run, and a failed migration leaves the site down.

Keep the previous image (`docker image ls graduation-mis`) until the new release has run for a while:
rolling back needs it. To roll back, see
[RUNBOOK.md → Roll back a release](RUNBOOK.md#roll-back-a-release).

**Rehearsed on 3 December 2026** on a workstation (Docker Desktop, Compose v5.6.1): upgrade, a failing
migration (old version kept serving), a new app that never became healthy (switched back
automatically), and a rollback; each checked with `/healthz` and a sign-in.

### 1.6 Try it on your own machine

The same files run on a workstation with Docker Desktop, using Caddy's internal certificate:

```sh
docker build --build-arg GIT_SHA="$(git rev-parse HEAD)" -t graduation-mis:0.9.0 .
cp deploy/compose/.env.example deploy/compose/.env
```

In `.env` set: `SITE_ADDRESS=localhost`, `CADDY_TLS=tls internal`, `HTTP_PORT=8080`, `HTTPS_PORT=8443`,
`DJANGO_ALLOWED_HOSTS=localhost`, `DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost:8443`,
`EMAIL_URL=consolemail://`, and fresh secrets. Then `up -d` and open <https://localhost:8443/> (accept the
certificate warning). Stop and delete everything, data included:
`docker compose -f deploy/compose/docker-compose.prod.yml down -v`.

### 1.7 TLS options

| Situation | `.env` |
|---|---|
| Public domain, ports 80/443 reachable from the internet | `SITE_ADDRESS=mis.example.org`, `CADDY_TLS=` (empty): Let's Encrypt, renewed automatically |
| Intranet name, no internet access to the server | `SITE_ADDRESS=mis.intranet.local`, `CADDY_TLS=tls internal`: Caddy's own CA. Install its root certificate (`docker compose … exec proxy cat /data/caddy/pki/authorities/local/root.crt`) on client machines |
| The organisation provides a certificate | Put the files in `deploy/compose/caddy/` and set `CADDY_TLS=tls /etc/caddy/cert.pem /etc/caddy/key.pem` |

Keep the `caddy_data` volume: it holds the certificates. Deleting it makes Caddy request new ones, and
Let's Encrypt limits how often that may happen.

### 1.8 What `manage.py check --deploy` reports

```sh
docker compose -f deploy/compose/docker-compose.prod.yml exec app python manage.py check --deploy
```

Two warnings are expected: `security.W005` (HSTS without subdomains) and `security.W021` (no HSTS
preload). Both are deliberate until HTTPS has been stable on the real domain (ADR 0018); anything else is
a problem to fix.

---

## Path 2: Google Cloud Run

> **UNTESTED AGAINST REAL GCP (as of 3 December 2026).** No GCP project or Neon database
> exists yet. The workflow has passed `actionlint` only, and the commands below have not been run. Run
> through this section once against a real project, fix what is wrong, then replace this notice with the
> date it was tested.

### 2.1 How a release reaches production

Pushing a tag `vX.Y.Z` runs [`.github/workflows/deploy.yml`](../.github/workflows/deploy.yml):

1. All CI checks on the tagged commit (the same `ci.yml` as every push).
2. Sign in to GCP with **Workload Identity Federation** (no service-account key exists anywhere).
3. Build the image and push it to Artifact Registry as `…/graduation-mis:X.Y.Z` and `…:<git SHA>`.
4. Record the revision serving now.
5. Run the `migrate` Cloud Run job with the new image. If it fails, stop: nothing else changed.
6. Deploy the service with the new image; send all traffic to the latest revision.
7. Smoke test: `/health` (the same check as `/healthz`; see below) must return `ok`, `db: ok` and the new git SHA within a minute.
   **If not, all traffic goes back to the recorded revision** and the workflow fails.
8. Point the `export-lakehouse` and `purge-rejected` jobs at the new image.

| Piece | Resource |
|---|---|
| Web service | Cloud Run service `graduation-mis` (scales to zero) |
| Migrations | Cloud Run job `migrate` |
| Nightly jobs | Cloud Run jobs `export-lakehouse`, `purge-rejected`, run by Cloud Scheduler |
| Database | Neon serverless Postgres ([ADR 0005](adr/0005-serverless-postgres.md)) |
| Secrets | Secret Manager |
| Exports | Cloud Storage bucket |
| Images | Artifact Registry |

### 2.2 One-time setup

Run these in Cloud Shell or with the `gcloud` CLI, signed in as a project owner.

**Region.** The app and the database must be close to each other, because one page runs many queries
and each one is a round trip. Neon has no African region; its nearest is Frankfurt. So the app runs in
`europe-west1` (Belgium: one of Google's cheapest pricing tiers, a few milliseconds from Frankfurt) and
Neon in AWS `eu-central-1` (Frankfurt). Users in East and West Africa then see roughly 150 ms of
network delay per page.

Set these variables first. **Cloud Shell forgets them when it disconnects: paste this block again
after any reconnect before continuing.**

```sh
PROJECT_ID="paste-your-project-id"   # replace with the project ID shown on the Cloud Console dashboard
REGION=europe-west1
GITHUB_REPO=joelnyongesa/graduation-mis
gcloud config set project "$PROJECT_ID"
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
RUN_SA="graduation-mis-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOY_SA="deployer@${PROJECT_ID}.iam.gserviceaccount.com"
SCHED_SA="scheduler@${PROJECT_ID}.iam.gserviceaccount.com"
EXPORT_BUCKET="${PROJECT_ID}-lakehouse"
SECRETS="DJANGO_SECRET_KEY=django-secret-key:latest,DATABASE_URL=database-url:latest,EXPORT_PSEUDONYM_SECRET=export-pseudonym-secret:latest,EMAIL_URL=email-url:latest,DEMO_USER_PASSWORD=demo-user-password:latest"
PLACEHOLDER=us-docker.pkg.dev/cloudrun/container/hello
```

**APIs and the image registry**

```sh
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  cloudscheduler.googleapis.com iamcredentials.googleapis.com sts.googleapis.com storage.googleapis.com
gcloud artifacts repositories create graduation-mis --repository-format=docker --location="$REGION"
```

**Service accounts**

| Account | Used by | Roles |
|---|---|---|
| `graduation-mis-run` | The service and all jobs at runtime | Secret accessor (on each secret), object admin on the export bucket |
| `deployer` | GitHub Actions | Cloud Run admin, Artifact Registry writer, may act as `graduation-mis-run` |
| `scheduler` | Cloud Scheduler | Cloud Run invoker (to start the jobs) |

```sh
for sa in graduation-mis-run deployer scheduler; do gcloud iam service-accounts create "$sa"; done

gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEPLOY_SA" --role=roles/run.admin
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEPLOY_SA" --role=roles/artifactregistry.writer
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" --member="serviceAccount:$DEPLOY_SA" --role=roles/iam.serviceAccountUser
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SCHED_SA" --role=roles/run.invoker
```

**Workload Identity Federation** (only this GitHub repository may act as `deployer`)

```sh
gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc github --location=global \
  --workload-identity-pool=github --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition="assertion.repository=='${GITHUB_REPO}'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${GITHUB_REPO}"
```

**Neon database**

At <https://neon.tech>, sign up (free plan), then **New project**: Postgres version **16**, region
**AWS Europe Central 1 (Frankfurt)**. On the project dashboard, click **Connect**, turn **Connection
pooling off**, and copy the connection string. It looks like
`postgresql://<user>:<password>@ep-<name>.eu-central-1.aws.neon.tech/neondb?sslmode=require…`
(the host must **not** contain `-pooler`). This is the value of the `database-url` secret below.

Why not the pooled string: it goes through PgBouncer in transaction mode, which needs
`DISABLE_SERVER_SIDE_CURSORS = True` in Django; the app does not set it.

**Export bucket**

```sh
gcloud storage buckets create "gs://${EXPORT_BUCKET}" --location="$REGION" \
  --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets add-iam-policy-binding "gs://${EXPORT_BUCKET}" \
  --member="serviceAccount:$RUN_SA" --role=roles/storage.objectAdmin
```

**Secrets** (type or paste each value when prompted; nothing lands in shell history)

| Secret | Value |
|---|---|
| `django-secret-key` | Output of `python3 -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `database-url` | The Neon connection string from above |
| `export-pseudonym-secret` | Output of `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` (a new run, not the same value). Never change it afterwards |
| `email-url` | `consolemail://` (no email server: password-reset links go to the logs) |
| `demo-user-password` | A password for all demo accounts, at least 12 characters, letters and digits, not a common word, e.g. the output of `python3 -c "import secrets; print(secrets.token_urlsafe(12))"`. It is shown to visitors in the README, so never reuse it |

Generate the three random values first and keep them in a text editor until the loop has finished.

```sh
for name in django-secret-key database-url export-pseudonym-secret email-url demo-user-password; do
  printf 'Value for %s: ' "$name"; read -rs value; echo
  printf '%s' "$value" | gcloud secrets create "$name" --data-file=-
  gcloud secrets add-iam-policy-binding "$name" --member="serviceAccount:$RUN_SA" --role=roles/secretmanager.secretAccessor
done
```

**Service and jobs**, created once with Google's sample image as a placeholder; the first release
replaces it. Settings and secrets set here are kept by every later deploy.

`--min-instances=0` scales to zero when idle (no cost, but the first visit after a quiet period waits a
few seconds while the container and Neon wake up); `--cpu-boost` shortens that wait;
`--max-instances=1` caps the cost if the site gets unexpected traffic.

```sh
gcloud run deploy graduation-mis --region="$REGION" --image="$PLACEHOLDER" --service-account="$RUN_SA" \
  --allow-unauthenticated --min-instances=0 --max-instances=1 --cpu-boost --memory=512Mi \
  --set-secrets="$SECRETS"

# A service answers on two addresses: the short one (shown by `gcloud run deploy`) and an older-style
# one (status.url). Django must allow both, or one of them returns "400 Bad Request".
SHORT_HOST="graduation-mis-${PROJECT_NUMBER}.${REGION}.run.app"
STATUS_HOST="$(gcloud run services describe graduation-mis --region="$REGION" --format='value(status.url)' | sed 's#https://##')"
echo "$SHORT_HOST $STATUS_HOST"
# ^@^ makes "@" the separator, so values may contain commas.
ENV_VARS="^@^DJANGO_ALLOWED_HOSTS=${SHORT_HOST},${STATUS_HOST}@DJANGO_CSRF_TRUSTED_ORIGINS=https://${SHORT_HOST},https://${STATUS_HOST}@EXPORT_URI=gs://${EXPORT_BUCKET}/lakehouse@DEMO_MODE=True@LOG_LEVEL=INFO"
gcloud run services update graduation-mis --region="$REGION" --set-env-vars="$ENV_VARS"

for job in "migrate:migrate,--noinput" "export-lakehouse:export_lakehouse" "purge-rejected:purge_rejected_submissions" "seed-demo:seed_demo"; do
  gcloud run jobs create "${job%%:*}" --region="$REGION" --image="$PLACEHOLDER" --service-account="$RUN_SA" \
    --set-secrets="$SECRETS" --set-env-vars="$ENV_VARS" --max-retries=0 --task-timeout=60m \
    --command=python --args="manage.py,${job#*:}"
done
```

`DEMO_MODE=True` is for the public demo only. `seed-demo` is not updated by the workflow; update its
image and run it by hand once after the first release (see 2.4). If you reconnected Cloud Shell, set
`SHORT_HOST`, `STATUS_HOST` and `ENV_VARS` again (the lines above) before using them.

**Cloud Scheduler**

```sh
for entry in "export-lakehouse:0 1 * * *" "purge-rejected:30 1 * * *"; do
  job="${entry%%:*}"; schedule="${entry#*:}"
  gcloud scheduler jobs create http "${job}-nightly" --location="$REGION" --schedule="$schedule" --time-zone=UTC \
    --http-method=POST \
    --uri="https://run.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}/jobs/${job}:run" \
    --oauth-service-account-email="$SCHED_SA"
done
```

**GitHub**

In the repository: Settings → Environments → create `production` (optionally with required reviewers).
Settings → Secrets and variables → Actions → **Variables** (none of these is secret):

| Variable | Value |
|---|---|
| `GCP_PROJECT_ID` | `$PROJECT_ID` |
| `GCP_REGION` | `$REGION` |
| `GCP_WIF_PROVIDER` | `projects/<PROJECT_NUMBER>/locations/global/workloadIdentityPools/github/providers/github` |
| `GCP_DEPLOY_SA` | `deployer@<PROJECT_ID>.iam.gserviceaccount.com` |
| `ARTIFACT_REPOSITORY` | `graduation-mis` |
| `CLOUD_RUN_SERVICE` | `graduation-mis` |

### 2.3 Release

On your machine, after the release's changes are merged into `main` (the example is release 0.10.0;
the tag must match the version heading in `CHANGELOG.md`):

```sh
git switch main
git pull
git tag -a v0.10.0 -m "v0.10.0"
git push origin v0.10.0
```

Watch the **Deploy** workflow in GitHub Actions. When it is green, `/health` on the service URL shows the
tag's commit SHA.

### 2.4 First release only: demo data

```sh
IMAGE="${REGION}-docker.pkg.dev/${PROJECT_ID}/graduation-mis/graduation-mis:0.10.0"   # the version you released
gcloud run jobs update seed-demo --region="$REGION" --image="$IMAGE"
gcloud run jobs execute seed-demo --region="$REGION" --wait
```

Locally the seed takes about 2.5 minutes; against a remote database every query is a network round trip,
so expect much longer (the job allows 60 minutes).

### 2.5 Cost, and shutting down

Expected cost for a low-traffic demo: close to zero. Cloud Run scales to zero and its monthly free tier
covers demo traffic; Neon's free plan covers the database; Secret Manager (5 secrets) and Cloud Scheduler
(2 jobs) are within their free allowances; Artifact Registry and the export bucket cost cents.
TODO(verify): check the current free tiers on Google's and Neon's pricing pages.

- Before anything else, create a budget alert: Cloud Console → **Billing** → **Budgets & alerts** →
  **Create budget**, amount **5 USD**, alerts at 50%, 90% and 100%.
- To stop every charge: Cloud Console → **IAM & Admin** → **Settings** → **Shut down** (the project is
  deleted after 30 days), and in Neon: **Project settings** → **Delete project**.

### 2.6 Known open points

- **Use `/health` on Cloud Run, not `/healthz`.** Cloud Run reserves some URL paths ending in `z` and
  answers them itself with a 404, so `/healthz` never reaches the app there. `/health` runs the same check.
  Found by the first real deploy (3 December 2026), which failed its smoke test and rolled back as designed.

- Cold start: Neon suspends when idle and Cloud Run scales to zero, so the first request after a quiet
  period is slow. TODO(verify): measure it; the smoke test allows about a minute.
- Cloud Logging shows Django's JSON log lines as structured entries; gunicorn's own start-up and access
  lines are plain text.
- `SENTRY_DSN` is not used by the app (no error-reporting library is installed). Errors appear in Cloud
  Logging.
