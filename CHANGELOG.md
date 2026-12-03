# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.10.3] - 2026-12-03

### Added

- Link previews: every page has a description, Open Graph tags and a 1200×630 preview image
  (`static/img/og-image.png`), so a shared link shows a title, text and picture in chat apps and on
  social sites.
- A favicon (SVG, ICO and a 180 px Apple touch icon). `/favicon.ico` redirects to the static icon.

## [0.10.2] - 2026-12-03

### Fixed

- A Field Mentor test failed by chance when a random ID contained the last three digits of the test
  national ID; it now checks for the full ID and the masked form. It blocked the 0.10.1 deploy.

## [0.10.1] - 2026-12-03

### Fixed

- Cloud Run deploys: the health check is also served at `/health`, and the deploy smoke test uses it.
  Cloud Run answers some paths ending in `z`, including `/healthz`, with its own 404, so the first
  deploy failed its smoke test and rolled back. `/healthz` is unchanged.

## [0.10.0] - 2026-12-03

Phase 9, part 1 — deployment and operations without cloud accounts (ADR 0018).

### Added

- Production deployment on a single VM with Docker Compose (`deploy/compose/`): Caddy for HTTPS
  (Let's Encrypt or an internal CA), a one-shot `migrate` service, an app health check, a crontab for
  the nightly export, rejected-submission purge and database backup, and `backup.sh`, `restore.sh` and
  `upgrade.sh`. `upgrade.sh` migrates with the new image while the old one serves, and switches back
  if the new app is not healthy. Tested on a workstation on 3 December 2026, including a rollback and a
  database restore.
- `.github/workflows/deploy.yml`: release tags deploy to Google Cloud Run (Workload Identity
  Federation, Artifact Registry, migrate job, smoke test of `/healthz`, automatic traffic rollback).
  **Not yet run against a real GCP project.**
- `docs/DEPLOYMENT.md` (both paths) and `docs/RUNBOOK.md` (incidents, escalation, rollback, restore,
  support tasks).
- A test that every variable in the `.env.example` files is documented in `docs/CONFIGURATION.md`.

### Changed

- The image has an `/app/exports` folder owned by the app user, so an export volume is writable.
- `ci.yml` can be called by the deploy workflow.
- `deploy/` and nested `.env` files are kept out of the image build context.
- `SENTRY_DSN` is documented as reserved and unused (no error-reporting library is installed).

## [0.9.0] - 2026-12-03

Phase 8 — Export and data protection (ADR 0017).

### Added

- `export_lakehouse [--date YYYY-MM-DD] [--full]` and `make export DATE=…`: one Parquet file per
  entity (14 entities) to `EXPORT_URI` (`file://` or `gs://`), at
  `<entity>/dt=YYYY-MM-DD/part-000.parquet`, incremental by `updated_at` or a full snapshot.
  Participants appear only as `participant_key` (HMAC-SHA256 with `EXPORT_PSEUDONYM_SECRET`).
- Data contracts, `schema_version` 1, for every exported entity in `docs/data-contracts/`.
- `anonymise_participant` management command and a Participant admin action, both with a
  confirmation step.
- `purge_rejected_submissions [--days 90]`: rejected Kobo submissions are deleted after a
  retention limit.
- A logging filter that redacts personal-data keys in every log record.
- Settings `EXPORT_URI` and `EXPORT_PSEUDONYM_SECRET` are now used (secret: at least 32
  characters). Dependencies: `pyarrow`, `google-cloud-storage`.

### Changed

- Anonymising a participant also empties the notes of visits to their businesses and redacts the
  processed Kobo payloads that held their data.
- The audit log masks mentor-visit notes.

## [0.8.0] - 2026-11-24

The dashboard follows the wireframes canvas (ADR 0016).

### Added

- Field Ledger design system in `static/css/app.css`: light and dark tokens, vendored Inter, Space
  Grotesk and JetBrains Mono, CSS-only motion; side menu on desktop, scrolling top bar under 820 px,
  phone app bar, bottom tab bar and More sheet under 640 px; theme system/light/dark in a cookie.
- Sign-in with demo buttons, password reset by email (`EMAIL_URL`), programme switcher, and designed
  403, 404 and 500 pages.
- Overview with five figures, cohort filter, CSS bar charts, "Needs attention" and the cohorts
  table; Government Viewer aggregates grouped by area level or cohort, with suppression.
- Households list and detail (reveal with a reason, survey timeline, graduation check, livelihood,
  eligibility), add survey, consent history, consent withdrawal, exit and anonymise.
- Five-step enrolment form with cascading locations and a server-calculated eligibility score.
- Businesses, business detail (record tranche, change status, visit timeline), savings groups
  (money split, members, ledger), Field Mentor home and the mentor visit form.
- Graduation page with per-household results and bulk graduation; raw submissions support page with
  status tiles, detail panel and reprocess.
- CSV exports: overview, households, businesses, graduation, savings group members, aggregates.
- Programme short name, eligibility threshold and seed-capital tranche plan; business status date;
  mentor visit source; duplicate count on raw submissions; reveal reason in the audit entry.

### Changed

- The mentor visit checklist has the wireframes' five items.
- `LOGIN_URL` sign-in page, theme values are now `system`, `light`, `dark`.

### Removed

- Pico CSS and Chart.js (replaced by `app.css` and CSS bar charts).

## [0.7.0] - 2026-11-23

Phase 7 — Dashboard.

### Added

- Web dashboard (ADR 0015): sign-in, programme switcher, overview (participants, active businesses,
  savings, seed capital disbursed, graduation rate per cohort, participants by status), households,
  businesses and savings groups (list and detail), mentor visit form, and a Kobo submissions support
  page for Programme Admins with reprocessing.
- HTMX filters that swap only the results table; every page also works without JavaScript.
- Charts (Chart.js) fed by small JSON endpoints that reuse the same selectors.
- Masked national ID and phone with an audited "Reveal" button for Programme Admins and M&E Officers.
- CSV downloads: households (codes only) for Programme Admins and M&E Officers; participants per area
  (suppressed) for Government Viewers too.
- Demo-mode buttons on the login page (ADR 0007); light, dark or automatic theme.
- A view test for each §7 ❌ that has a dashboard page, and Field Mentor area scoping tests.

### Changed

- `LOGIN_URL` is now the dashboard sign-in (`/accounts/login/`); the admin keeps its own login.

### Dependencies

- `django-htmx` (listed in SPEC.md §4). Vendored: Pico CSS 2.0.6, HTMX 2.0.4, Chart.js 4.4.7.

## [0.6.0] - 2026-11-23

Phase 6 — Kobo/ODK ingestion.

### Added

- Webhook `POST /api/v1/integrations/kobo/<form_slug>/` for household enrolments, mentor visits and
  outcome surveys, authenticated by a per-form `X-Ingest-Token` (ADR 0014).
- `FormMapping` (programme, slug, form type, field map validated against each programme's own
  eligibility questions) and `RawSubmission`, stored before any processing.
- Idempotency: a repeated submission UUID answers 200 `duplicate` and creates nothing (database
  constraint on source + UUID).
- Bad data is rejected with 422, the per-field error is stored, and every write rolls back.
- `manage.py reprocess_submissions --status rejected [--form <slug>]` and an admin action;
  `manage.py rotate_ingest_token --form <slug>`.
- Support admin for raw submissions: status, form and error filters; payload values hidden.
- Synthetic sample payloads in `tests/fixtures/kobo/`.

### Security

- Ingest tokens are stored as SHA-256 hashes and compared in constant time.
- Names, national ID and phone in processed enrolment payloads are replaced with `[redacted]`.

## [0.5.0] - 2026-11-23

Phase 5 — API v1.

### Added

- Read-only REST API at `/api/v1/` for programmes, areas, cohorts, households, participants,
  businesses, savings groups, disbursements, mentor visits, surveys and graduation results (ADR 0013).
- API keys bound to one programme (`Authorization: Api-Key <key>`), stored as hashes, created in the
  admin or with `manage.py create_api_key`, revocable and expirable; creation is audit-logged.
- Signed-in Programme Admins and M&E Officers can read the API with `?programme=<code>`; Field Mentors,
  Government Viewers and users without a membership are refused.
- `updated_since` filter on every resource, plus `area` (with everything below it), `cohort`, `status`,
  `round`, `business` and `household` filters where they apply. Page-number pagination, 50 per page,
  at most 200.
- One error format, `{"error": {"code", "message", "details"}}`, for every API error.
- Per-key rate limit from `API_THROTTLE_RATE` (default `120/min`).
- OpenAPI schema at `/api/v1/schema/` and Swagger UI at `/api/v1/docs/` (vendored, no CDN;
  authenticated-only in production).
- Endpoint tests for each §7 ❌ that applies to the API.

### Security

- The API never returns participant names, national IDs, phone numbers, household eligibility
  answers or mentor-visit notes.
- DRF's default permission denies everything; each view declares its own.

### Dependencies

- `djangorestframework`, `drf-spectacular`, `django-filter`, `djangorestframework-api-key`
  (all listed in SPEC.md §4); dev: `djangorestframework-stubs`.

## [0.4.0] - 2026-11-23

Phase 4 — Livelihoods and monitoring.

### Added

- `livelihoods` app: businesses with 1–3 owners, seed-capital disbursements numbered by tranche,
  Business Savings Groups with memberships and savings/loan entries, all created through services.
- `monitoring` app: outcome surveys (baseline, midline, endline), configurable graduation criteria with
  database checks that the operator fits the metric, and mentor visits with a fixed yes/no checklist,
  recorded only by a Field Mentor covering the business's area.
- Graduation engine: `evaluate_household` explains each criterion (pass, fail, missing, not applicable);
  `graduate_household` graduates eligible households and stores a `GraduationRecord` with the evidence
  (ADR 0012). New capability `graduate_household` for Programme Admins and M&E Officers.
- Permission-scoped selectors for businesses, disbursements, savings groups, mentor visits, surveys and
  graduation results. Businesses are scoped for Field Mentors through their owners' households.
- `seed_demo` now also creates synthetic criteria, savings groups, businesses, disbursements, mentor
  visits, surveys and graduations for both demo programmes.
- `docs/GRADUATION.md` with a worked example checked by a test; ADR 0012.

### Changed

- Graduation criteria can no longer be deleted in the admin; untick "active" instead.

## [0.3.0] - 2026-11-23

Phase 3 — Permissions.

### Added

- Capability matrix for the four roles of SPEC.md §7 in `apps/core/permissions.py`, with
  `has_capability` and `require`. Deny by default: anonymous or inactive users, inactive programmes and
  users without a membership (superusers included) get nothing (ADR 0010).
- Area-subtree scoping: Field Mentors see their assigned areas and everything below them.
- Permission-scoped selectors for areas, households and participants. Government Viewers get no
  record-level data.
- Masked national ID and phone (last three characters), and `reveal_identity`, which shows a value in
  full only to Programme Admins and M&E Officers and writes an audit-log `access` entry without the value.
- Participant counts by cohort, sex, status or top-level area, with small-number suppression for
  Government Viewers (primary and secondary; ADR 0011).
- ADR 0010 (role-based permissions) and ADR 0011 (small-number suppression).

### Changed

- `Faker` is now a runtime dependency, so `seed_demo` can run in the production image (ADR 0007).
- `make check` and CI now fail when `uv.lock` is out of date with `pyproject.toml` (`make lock-check`).

## [0.2.0] - 2026-11-23

Phase 2 — Core domain and configuration.

### Added

- Audit logging with `django-auditlog`: every model change is recorded with the signed-in user as actor.
  `User` is audited without its password hash or last-login time.
- `DEMO_MODE` and `DEMO_USER_PASSWORD` settings (ADR 0007).
- `Programme` model: code, three-letter code prefix, country, currency, time zone, admin level names and
  eligibility questions, with database constraints on formats and level count, and a Django admin screen.
- Eligibility-questions JSON validation (`apps/core/schemas.py`): `boolean` and `choice` questions with
  points; errors name the exact location of the problem.
- `AdminArea` geography tree: unique codes per programme, unique sibling names, level checked against the
  parent and the programme's levels. A programme cannot drop a level that has areas. Admin screen.
- ADR 0008: cross-row invariants are enforced in application code.
- `ProgrammeMembership`: one role per user per programme (Programme Admin, M&E Officer, Field Mentor,
  Government Viewer). Field Mentors must have at least one area, and areas must be in the same programme;
  enforced by `core.services.set_membership_areas` and the admin form.
- Human-readable codes such as `KEN-2026-000123`: `core.services.next_code` with a locked `CodeSequence` row
  per programme, record type and year; the year follows the programme's time zone. ADR 0009.
- `seed_demo` management command and `make seed`: the Kenya and Kaduna demo programmes with geography
  (24 lowest-level areas each), two cohorts, 300 synthetic households each with consented participants, and
  one demo account per role in both programmes. Idempotent; `--reset` (only with `DEMO_MODE` or `DEBUG`)
  deletes only demo data. Demo accounts get `DEMO_USER_PASSWORD` when `DEMO_MODE=True`, otherwise no usable
  password.
- `participants` app: `Cohort` (end after start, unique name per programme) and `Household` (unique code,
  size at least 1, lowest-level area in the same programme, answers matching the programme's questions).
  `participants.services.register_household` assigns the code and the eligibility score.
- A programme's eligibility questions cannot change once it has households.
- `Participant` (unique code, status and exit-reason rules, plausible year of birth), `ParticipantIdentity`
  (national ID and phone kept apart; phone in international format) and `ConsentRecord` (known method,
  withdrawal after it was obtained, at most one active consent per participant).
- Names, national IDs and phone numbers are masked as `[redacted]` in the audit log, so anonymisation
  leaves no personal values behind there.
- `participants.services.enrol_participant`: enrols a participant only with consent, obtained in the past by
  a member of the programme, into a cohort of the household's programme. Participant, consent and identity
  are saved in one transaction. Logs carry codes only.
- Admin screens for cohorts, households and participants. Households and participants cannot be added or
  deleted there (services only); consent records show read-only on the participant; identity data has no
  admin screen yet (masking arrives in Phase 3); search matches codes only, so names never appear in URLs.

## [0.1.0] - 2026-11-22

Phase 1 — Foundation.

### Added

- Repository layout with a modular-monolith structure (`config/`, `apps/`, `tests/`, `docs/`).
- Split settings: `config/settings/base.py`, `local.py`, `test.py` and `production.py`, selected with
  `DJANGO_SETTINGS_MODULE`. Configuration read from environment variables via `django-environ`; `.env` is
  read in local development only.
- Custom `User` model (`core.User`): email as the login, UUID primary key, `full_name`, email stored
  lowercase and unique case-insensitively.
- Abstract `TimeStampedModel` (`created_at`, `updated_at`) and `BaseModel` (UUID primary key plus timestamps)
  in `apps/core/models.py`.
- Django admin for users.
- `GET /healthz` health check: returns `{"status": "ok", "db": "ok", "version": "<GIT_SHA>"}`, or HTTP 503
  when the database is unreachable. No authentication and no data. Exempt from the HTTPS redirect.
- Production security settings: HTTPS redirect, secure cookies, HSTS (30 days), proxy SSL header, JSON logs
  to stdout, compressed static files served by whitenoise.
- `Dockerfile` (Debian 13 slim, non-root, multi-stage) and `docker-compose.yml` (app and PostgreSQL 16 on
  host port 5433); migrations run on app start.
- `devtools` image stage and `tools` Compose service, so `make check-docker` runs every check in Linux on
  hosts that cannot run Python locally.
- `Makefile` with targets: `help`, `up`, `down`, `logs`, `db`, `migrate`, `superuser`, `shell`, `test`,
  `cov`, `lint`, `fmt`, `type`, `migrations-check`, `check`, `check-docker`.
- CI workflow (GitHub Actions): dependency sync, ruff lint and format check, mypy, missing-migrations check,
  pytest with coverage against PostgreSQL 16, and a Docker build.
- Dependabot weekly updates for GitHub Actions and uv dependencies.
- Pre-commit hooks: ruff and detect-secrets.
- Documentation: `README.md`, `docs/ARCHITECTURE.md`, `docs/CONFIGURATION.md`, ADRs 0001–0007, pull request
  template.

[Unreleased]: https://github.com/joelnyongesa/graduation-mis/compare/v0.10.3...HEAD
[0.10.3]: https://github.com/joelnyongesa/graduation-mis/compare/v0.10.2...v0.10.3
[0.10.2]: https://github.com/joelnyongesa/graduation-mis/compare/v0.10.1...v0.10.2
[0.10.1]: https://github.com/joelnyongesa/graduation-mis/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/joelnyongesa/graduation-mis/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/joelnyongesa/graduation-mis/releases/tag/v0.1.0
