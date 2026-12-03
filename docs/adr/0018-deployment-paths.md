# 0018. Deployment paths: Compose on a VM, and Cloud Run by tag

## Status

Accepted — 2026-12-03. The Compose path was tested on a workstation on 3 December 2026. The Cloud Run
path is written but **untested against real GCP** (no GCP project or Neon account yet).

## Context

SPEC.md §14 asks for two deployment paths: Docker Compose on a single on-premise VM (what a government
ICT team is most likely to run) and Google Cloud Run (the hosted demo). §15 fixes the Cloud Run release
order: build, migrate as a job, deploy, smoke test, roll back on failure. ADR 0004 rules out a task queue:
scheduled work runs as scheduled commands. The development `docker-compose.yml` runs `runserver` with the
source mounted and migrates on start; neither is safe in production.

## Decision

**VM path** (`deploy/compose/`):

- A separate `docker-compose.prod.yml`; the development file is unchanged.
- **Caddy** in front of gunicorn for TLS. It gets and renews a Let's Encrypt certificate by itself for a
  public domain, or uses its own CA (`tls internal`) on an intranet. Caddy replaces client-sent
  `X-Forwarded-Proto` headers, so Django's `SECURE_PROXY_SSL_HEADER` cannot be spoofed through it.
  The Caddyfile is mounted as a folder, because editors replace files on save and a single-file mount
  keeps the old one.
- A one-shot **`migrate` service** runs before the app, which starts only if it exits 0. This mirrors the
  Cloud Run migrate job and removes the migrate-on-start race seen in development.
- The **image is built on the VM** from a release tag and named `graduation-mis:<version>`.
  `APP_VERSION` in `deploy/compose/.env` selects the image. No container registry is needed on premises.
- **`upgrade.sh <version>`** switches versions (upgrade or rollback) in the Cloud Run order: backup,
  migrate with the new image while the old app serves, switch, and switch back if the new app is not
  healthy within 2 minutes. A plain `up -d` is not enough: the rehearsal showed Compose removes the old
  app container before the migrate service runs, so a failed migration left the site down.
- **Host cron** runs the nightly export, the rejected-submission purge and a `pg_dump` backup, each in a
  throw-away container (`run --rm --no-deps`).
- `deploy/` is excluded from the image build context, so `deploy/compose/.env` (production secrets) can
  never be copied into an image.

**Cloud Run path** (`.github/workflows/deploy.yml`):

- Runs on `v*.*.*` tags, after calling `ci.yml` on the same commit.
- Workload Identity Federation; no service-account key exists.
- Image tagged with the version and the git SHA; `/health` must report that SHA for the smoke test to
  pass.
- The revision serving before the deploy is recorded; if the smoke test fails, all traffic goes back to it.
  After every deploy traffic is set `--to-latest`, because a rollback pins traffic to one revision.
- Three Cloud Run jobs use the release image: `migrate` (run during deploy), `export-lakehouse` and
  `purge-rejected` (run by Cloud Scheduler). The scheduled jobs are moved to the new image only after the
  smoke test passes.
- Non-secret settings come from GitHub repository variables; secrets live in Secret Manager and are
  attached to the service and jobs once, at setup. `gcloud run deploy --image` keeps them.

## Consequences

- **`/health` beside `/healthz`.** SPEC.md §13 names `/healthz`, but Cloud Run reserves some paths ending
  in `z` and answers them with a 404 itself. The same check is also served at `/health`, which the Cloud
  Run smoke test uses; `/healthz` stays for the VM path and the spec.
- An ICT team runs four containers and one crontab, with no registry and no cloud account.
- Caddy is one more image to keep up to date (pinned to a minor version in the Compose file).
- Rollback on either path is safe only while migrations stay backward compatible (SPEC.md §15).
- Backups on the VM are local files; copying them off the server is the operator's job
  (docs/RUNBOOK.md).
- The Cloud Run workflow cannot be trusted until it has run once against a real project.
- `check --deploy` reports `security.W005` and `security.W021` (HSTS subdomains and preload). Both are
  deliberate until HTTPS is proven on the real domain; the settings are not silenced.

## Alternatives considered

- **nginx with certbot** for TLS: widely known, but two components and renewal configuration where Caddy
  needs neither.
- **Migrate in the app container's start command** (as in development): races when more than one
  container starts and hides migration failures in app logs.
- **A scheduler container** (for example, a cron image in Compose): one more image to maintain, for
  three lines of host crontab.
- **A registry for the VM** (pull images built by CI): needs a registry the VM can reach; building from a
  tag works offline once the base images are cached.
- **Deploy with `--no-traffic` and promote after a smoke test** on Cloud Run: avoids serving a bad
  revision for a minute, but differs from the order SPEC.md §15 fixes. Revisit after the first real
  deploy.
