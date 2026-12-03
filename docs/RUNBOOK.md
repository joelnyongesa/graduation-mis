# Runbook

How to keep Graduation MIS running: what to check when something goes wrong, who fixes it, and the
procedures for rollback, restore and support tasks. Installation and upgrades are in
[DEPLOYMENT.md](DEPLOYMENT.md).

Commands are for the **VM deployment** and run from the repository root on the server
(`/opt/graduation-mis`). To keep them short, set this once per shell:

```sh
C="docker compose -f deploy/compose/docker-compose.prod.yml"
```

Cloud Run equivalents are given where they differ. **They are untested against real GCP (as of
3 December 2026).**

## Tested procedures

| Procedure | Where | Last tested | Result |
|---|---|---|---|
| Roll back a release | VM (Compose) | 3 December 2026, workstation rehearsal | Upgrade to a test image, then back; `/healthz` version and sign-in checked each way |
| Upgrade with a failing migration | VM | 3 December 2026 | Old version kept serving; nothing switched |
| Upgrade where the new app never becomes healthy | VM | 3 December 2026 | Switched back automatically within 2 minutes |
| Restore the database from a backup | VM | 3 December 2026 | Schema dropped, restored from `backup.sh` output; row counts equal (600 households, 600 participants, 1,500 surveys) |
| Roll back a release | Cloud Run | **Never** | — |

Retest after any change to `deploy/` or to the deploy workflow, and update this table.

## Who does what

| Level | Who | Does |
|---|---|---|
| **L1** | Programme Admin or help desk | Takes the report; checks whether it is one user or everyone; resets passwords and fixes roles in the app; reprocesses rejected Kobo submissions from the "Raw submissions" page; escalates |
| **L2** | Server operator (ICT team) | Everything with shell access: container status, logs, restarts, disk, certificates, backups, restore, rollback, cron jobs, secrets |
| **L3** | Application developer | Bugs in the code, failing migrations, data repairs, anything needing a code change or a new release |

| Symptom | Start at | Escalate to L3 when |
|---|---|---|
| One user cannot sign in or sees too little | L1 | Their membership and role are right and it still fails |
| Site down or `/healthz` not `ok` | L2 | A restart and a rollback both fail |
| Kobo submissions rejected | L1 | The error names something other than form data or a missing area/mapping |
| Nightly export or backup missing | L2 | The command fails with a Python error (traceback) |
| Wrong figures on a dashboard | L1 → L3 | Always, with the page, programme and filters used (never participant names) |

When escalating, send: what was seen and when (UTC), what was tried, `/healthz` output, and the last 100
log lines (`$C logs --tail 100 app`). Logs hold codes and IDs, never names or ID numbers (SPEC.md §8),
so they can be shared with L3.

## First checks (L2)

```sh
$C ps -a                                    # every service running; migrate "Exited (0)"
curl -fsS https://<site>/healthz             # {"status": "ok", "db": "ok", "version": "<sha>"}
$C logs --tail 100 app                       # one JSON object per line; look for "severity": "ERROR"
$C logs --tail 50 proxy                      # certificate and connection problems
df -h / && docker system df                  # disk
```

On Cloud Run use `/health` instead of `/healthz` (same response): Cloud Run answers `/healthz` itself
with a 404.

`/healthz` runs `SELECT 1`. It proves the app is up and the database answers, **not** that the tables
exist: after a bad restore it can say `ok` while every page fails.

## Incidents

### Site does not load at all

- **Checks:** `$C ps -a`. Is `proxy` running? Does `curl -k https://localhost/healthz` work on the server
  itself? Is the domain's DNS pointing at this server? Is the firewall open on 80 and 443?
- **Fix:** if containers are stopped (for example after a reboot with Docker disabled):
  `sudo systemctl enable --now docker`, then `$C up -d`. If only the outside cannot reach it, it is DNS or
  the firewall.

### "502 Bad Gateway" from the site

Caddy is up but the app is not.

- **Checks:** `$C ps -a app` and `$C logs --tail 100 app`. `Exited` or restarting: read the last error.
  A missing variable is named in the error (`DJANGO_SECRET_KEY`, `DATABASE_URL`, …).
- **Fix:** correct `deploy/compose/.env`, then `$C up -d`. If it started after an upgrade, roll back
  (below) and escalate to L3.

### `/healthz` says `"db": "error"` (HTTP 503)

- **Checks:** `$C ps -a db`, `$C logs --tail 50 db`. Disk full (`df -h`) is the most common cause.
  Did someone change `POSTGRES_PASSWORD` in `.env`? (The database keeps the password it was created with.)
- **Fix:** free disk space (below); `$C restart db`. If the password changed, put the old one back.
- **Cloud Run:** check the Neon project is not suspended or out of free-tier quota, and that the
  `database-url` secret is current.

### Pages fail (500 error) but `/healthz` is `ok`

- **Checks:** `$C logs --tail 100 app` shows the error. `relation "…" does not exist` means migrations
  did not run or a restore was incomplete: `$C logs migrate`.
- **Fix:** `$C run --rm --no-deps migrate`. If that fails, or the error is something else, roll back and
  escalate to L3.

### Browser shows a certificate warning

- **Checks:** `$C logs proxy | grep -i -E "error|acme"`. Let's Encrypt needs port 80 reachable from the
  internet and DNS pointing at the server. Is `SITE_ADDRESS` exactly the domain users type?
- **Fix:** open port 80, fix DNS, then `$C restart proxy`. Do not delete the `caddy_data` volume
  (repeated requests hit Let's Encrypt's rate limits). With `tls internal`, the warning is expected
  until Caddy's root certificate is installed on client machines (DEPLOYMENT.md 1.7).

### Kobo submissions are rejected

Rejected submissions are stored, never lost (ADR 0014). Each one records why.

- **Checks (L1):** in the app, the "Raw submissions" page
  (`/p/<programme code>/support/submissions/`): filter by "rejected" and read the error. Common causes:
  an area code not in the programme's geography, a household code that does not exist, a value outside
  its allowed list.
- **Fix:** correct the cause (add the area, fix the form mapping in `/admin/`), then reprocess — see
  [Reprocess rejected submissions](#reprocess-rejected-submissions). Rejected submissions are deleted
  after 90 days by the nightly purge, so fix them before then.

### Kobo gets "401" from the ingestion endpoint

The form's `X-Ingest-Token` header does not match. Someone rotated the token, or the Kobo REST service
was set up with a typo. Issue a new token: [Rotate a Kobo ingest token](#rotate-a-kobo-ingest-token).

### Nightly export or purge did not run

- **Checks:** `tail -50 /var/log/graduation-mis/export.log` (or `purge.log`); `crontab -l`.
  `EXPORT_URI is not set` or `EXPORT_PSEUDONYM_SECRET … at least 32` means `.env` is incomplete.
- **Fix:** correct `.env`. Run the missed day by hand (each date is its own partition, so this is safe):
  `$C run --rm --no-deps app python manage.py export_lakehouse --date 2026-12-01`.
- **Cloud Run:** Cloud Scheduler → `export-lakehouse-nightly` → last run; Cloud Run → Jobs →
  `export-lakehouse` → executions and logs. Run once: `gcloud run jobs execute export-lakehouse --region <region> --args=manage.py,export_lakehouse,--date,2026-12-01`.

### Password-reset emails do not arrive

- **Checks:** `$C logs app | grep -i -E "smtp|mail"`. Is `EMAIL_URL` set to the SMTP server (not
  `consolemail://`)? Does the server allow outbound port 587?
- **Fix:** correct `EMAIL_URL`, `$C up -d`. Meanwhile an admin can set a password in `/admin/`.

### Disk is full or nearly full

- **Checks:** `df -h /`, `docker system df`, `du -sh backups /var/log/graduation-mis`.
- **Fix:** copy old backups elsewhere and delete them here; remove old images, **keeping the current and
  the previous release**: `docker image ls graduation-mis`, then `docker image rm graduation-mis:<old>`;
  `docker builder prune` clears the build cache. Never run `docker volume prune` (it can delete the
  database).

### API clients get "429 Too Many Requests"

The per-key rate limit (`API_THROTTLE_RATE`, default `120/min`) was reached. Ask the client to slow
down or page with `updated_since`; raise the limit in `.env` only if the server copes, then `$C up -d`.

### A user cannot sign in, or sees the wrong programme or areas (L1)

Check in `/admin/` → Programme memberships: one membership per programme, the right role, and for Field
Mentors the right areas. Password: "Forgot password?" on the sign-in page, or an admin sets one.

## Procedures

### Roll back a release

Use when a new release misbehaves. Safe because every release's migrations stay compatible with the
previous release (SPEC.md §15); the database is **not** rolled back.

**VM** (tested 3 December 2026):

```sh
docker image ls graduation-mis              # find the previous version's image
sh deploy/compose/upgrade.sh 0.9.0          # the previous version
curl -fsS https://<site>/healthz             # version is the previous SHA
```

If the previous image was deleted, rebuild it from its tag first (DEPLOYMENT.md 1.5). Then tell L3 which
version failed and why.

**Cloud Run** (untested):

```sh
gcloud run revisions list --service graduation-mis --region <region>     # newest first
gcloud run services update-traffic graduation-mis --region <region> --to-revisions <previous revision>=100
gcloud run jobs update export-lakehouse --region <region> --image <previous image>
gcloud run jobs update purge-rejected   --region <region> --image <previous image>
```

The next release tag sends traffic to the latest revision again (the workflow runs `--to-latest`).

### Restore the database

Replaces **all** data with a backup. Use only for data loss or corruption, after L3 agrees; anything
entered since the backup is lost (Kobo submissions can be re-sent from Kobo).

**VM** (tested 3 December 2026):

```sh
ls -lt backups/ | head                                   # pick the backup
sh deploy/compose/backup.sh                              # first, keep what is there now
sh deploy/compose/restore.sh backups/graduation_mis-<time>.dump   # asks you to type "restore"
curl -fsS https://<site>/healthz
```

The script stops the app, restores in one transaction (all or nothing), and starts the app again. Then
sign in and open a household to check: `/healthz` alone does not prove the tables are back.

To restore on a **new** server: install as in DEPLOYMENT.md with the same `.env` (the same
`EXPORT_PSEUDONYM_SECRET`), `$C up -d`, copy the backup file to `backups/`, then run `restore.sh`.

**Cloud Run / Neon** (untested): use Neon's point-in-time restore (branch from a past time) and point
the `database-url` secret at it, or restore a `pg_dump` file with `pg_restore --clean --if-exists
--no-owner -d "<neon url>" <file>`. TODO(verify): Neon's restore window on the free tier.

### Reprocess rejected submissions

After fixing the cause (above). In the app: "Raw submissions" page, open the submission, "Reprocess".
For many at once (L2):

```sh
$C run --rm --no-deps app python manage.py reprocess_submissions --status rejected
$C run --rm --no-deps app python manage.py reprocess_submissions --status rejected --form <form slug>
```

Processed submissions are never processed twice; ones that still fail stay `rejected` with the new
reason.

### Rotate a Kobo ingest token

```sh
$C run --rm --no-deps app python manage.py rotate_ingest_token --form <form slug>
```

The new token is printed once. Paste it into the form's REST service in Kobo as the `X-Ingest-Token`
header. The old token stops working at once, so do both steps together.

### Anonymise a participant (exit, or consent withdrawn)

Normally done by a Programme Admin or M&E Officer in the app (household page → withdraw consent, or
exit the participant). From the server, for a written request:

```sh
$C run --rm --no-deps app python manage.py anonymise_participant <participant code> --reason <reason> --by <staff email>
```

It asks for the code again to confirm, and cannot be undone. See [DATA_PROTECTION.md](DATA_PROTECTION.md).

### Change a secret

| Secret | Effect of changing it |
|---|---|
| `DJANGO_SECRET_KEY` | Everyone is signed out; password-reset links already sent stop working |
| `POSTGRES_PASSWORD` | Must be changed inside Postgres first (`ALTER USER graduation_mis PASSWORD '…'`), then in `.env` |
| `EXPORT_PSEUDONYM_SECRET` | **Do not change.** Every `participant_key` in the lakehouse would change and history could not be joined |
| SMTP password in `EMAIL_URL` | None, once correct |

After editing `.env`: `$C up -d`. On Cloud Run: add a new secret version
(`printf '%s' "<value>" | gcloud secrets versions add <name> --data-file=-`), then deploy a new
revision (`gcloud run services update graduation-mis --region <region>`) so it is read.

### Back up by hand

`sh deploy/compose/backup.sh`. Cron runs it nightly at 02:00 UTC and keeps 14 days (`KEEP_DAYS`).
Copy `backups/` off the server; check now and then that a recent file exists and is not tiny.
