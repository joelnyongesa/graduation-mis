# Architecture

## Purpose

Graduation MIS records the delivery of a poverty-graduation programme (enrolment, seed capital, mentoring,
savings groups) and measures household progress against configurable graduation criteria. It must be simple
enough for a government ICT team with moderate Django skills to deploy, run and support.

This document describes the system as it stands in **Phase 2** and marks what is planned for later phases.

## System context

```mermaid
flowchart LR
    subgraph Users["Users (web browser)"]
        PA[Programme Admin]
        ME[M&E Officer]
        FM[Field Mentor]
        GV[Government Viewer]
    end

    Kobo["KoboToolbox / ODK<br/>(field data collection)"]
    Client["API client<br/>(machine, API key)"]

    subgraph MIS["Graduation MIS (one Django app)"]
        Web["Web UI + Django admin"]
        API["REST API /api/v1/"]
        Ingest["Kobo ingestion endpoint"]
        Export["Nightly export job"]
        Health["/healthz"]
    end

    DB[(PostgreSQL 16)]
    Lake[("Lakehouse storage<br/>(Parquet files)")]
    Probe["Platform health probe"]

    Users -->|HTTPS, session login| Web
    Client -->|HTTPS, API key| API
    Kobo -->|HTTPS POST, ingest token| Ingest
    Probe -->|GET| Health
    Web --> DB
    API --> DB
    Ingest --> DB
    Health --> DB
    Export -->|reads| DB
    Export -->|writes Parquet| Lake
```

In Phase 2 the Django admin, `/healthz`, PostgreSQL and the `seed_demo` command exist. The API (Phase 5),
Kobo ingestion (Phase 6), dashboard (Phase 7) and export (Phase 8) are planned.

## Modular monolith

The system is one Django project deployed as one container image. It is split into apps with clear
boundaries. See [ADR 0001](adr/0001-modular-monolith.md).

| App | Responsibility | Status |
|---|---|---|
| `core` | `User`, `TimeStampedModel`, `BaseModel`, health check; `Programme` (configuration), `AdminArea` (geography tree), `ProgrammeMembership` (roles), `CodeSequence` (human-readable codes); eligibility-questions validation; `seed_demo`. Later: permissions | **Exists (Phases 1–2)**; permissions Phase 3 |
| `participants` | `Cohort`, `Household`, `Participant`, `ParticipantIdentity`, `ConsentRecord`; household registration with eligibility scoring; enrolment with consent | **Exists (Phase 2)** |
| `livelihoods` | `Business`, `Disbursement`, `SavingsGroup`, memberships, `SavingsEntry` | Planned, Phase 4 |
| `monitoring` | `MentorVisit`, `OutcomeSurvey`, `GraduationCriterion`, graduation engine | Planned, Phase 4 |
| `integrations/kobo` | Webhook, `RawSubmission`, `FormMapping`, processors | Planned, Phase 6 |
| `integrations/export` | Lakehouse export, data contracts | Planned, Phase 8 |
| `api` | v1 routers, serializers, viewsets (thin) | Planned, Phase 5 |
| `dashboard` | Server-rendered HTMX views and templates | Planned, Phase 7 |

### Layering rule

```
views / serializers / management commands
                │
                ▼
     services (writes)   selectors (reads, permission-scoped)
                │
                ▼
             models (data and invariants only)
```

- **Models** hold data and database constraints. No business logic in `save()` or signals.
- **Services** (`services.py`) perform writes and business rules. Multi-row writes run in
  `transaction.atomic()`.
- **Selectors** (`selectors.py`) perform reads and always scope by programme and user role.
- **Views, serializers and commands** only parse input, call services or selectors, and render output.

Apps may call each other's services and selectors. They should not reach into another app's models to
write data.

### Write path and validation

Every write goes through a service, for example `participants.services.register_household` or
`participants.services.enrol_participant`. A service validates its input, calls the model's `full_clean()`,
and writes inside `transaction.atomic()`, so a failure leaves nothing half-written. The Django admin runs the
same model `clean()` on every save. For example, enrolment creates the `Participant`, its `ConsentRecord`
and its optional `ParticipantIdentity` together, or not at all.

Invariants are enforced at two levels:

- **Single-row rules** (formats, allowed values, uniqueness, date order) are database constraints
  (`CheckConstraint`, `UniqueConstraint`), so they hold even for writes that bypass the application.
- **Cross-row rules** (an area is one level below its parent; a household sits in a lowest-level area of its
  own programme; household and cohort share a programme; a Field Mentor's areas belong to the programme) are
  checked in model `clean()` and in services. See
  [ADR 0008](adr/0008-cross-row-invariants-in-application-code.md). Code must never write these models with
  `bulk_create()`, `QuerySet.update()` or raw SQL.

Human-readable codes (`KEN-2026-000123`) come from `core.services.next_code`, which locks a
`CodeSequence` row per programme, record type and year. See [ADR 0009](adr/0009-human-readable-codes.md).

Every model change is recorded by `django-auditlog`, with the signed-in user as the actor. The only exception
is the `CodeSequence` counter (ADR 0009); `User` entries leave out the password hash. Participant names,
national IDs and phone numbers are recorded as `[redacted]` (`apps/core/audit.py`): the log shows who changed
which field and when, but never the value, so anonymisation leaves no copy behind.

## Request flow

### Web request (admin now; dashboard from Phase 7)

1. The browser sends an HTTPS request. In production, Cloud Run terminates TLS and forwards the request
   with `X-Forwarded-Proto: https`; Django trusts this header (`SECURE_PROXY_SSL_HEADER`).
2. `gunicorn` passes the request to Django (WSGI, `config.wsgi`).
3. Middleware runs: security (HTTPS redirect, HSTS), whitenoise (static files), sessions, CSRF,
   authentication, and the audit log middleware (records the signed-in user as the actor of any change).
4. The URL router (`config/urls.py`) selects the view.
5. The view checks permissions, calls a selector or service, and renders a template.
6. Logs go to stdout (JSON in production). Logs carry IDs and codes, never personal data.

### Health check (`GET /healthz`)

1. Accepts `GET` and `HEAD` only. No authentication. Returns no programme data.
2. Exempt from the HTTPS redirect, so platform probes over plain HTTP get a real answer, not a 301.
3. Runs a trivial query against the database.
4. Returns `200 {"status": "ok", "db": "ok", "version": "<GIT_SHA>"}`, or
   `503 {"status": "error", "db": "error", "version": "<GIT_SHA>"}` if the database is unreachable.
5. `version` is the `GIT_SHA` environment variable, set at image build time (`--build-arg GIT_SHA=…`).
   It is `dev` when not set.

## Data flows

### Ingestion from KoboToolbox/ODK — planned, Phase 6

Store first, then process. See [ADR 0006](adr/0006-raw-submission-store-then-process.md).

1. Kobo POSTs a submission to `/api/v1/integrations/kobo/<form_slug>/` with an `X-Ingest-Token` header.
2. The token is checked with a constant-time comparison. Wrong token → 401.
3. The payload is saved as a `RawSubmission` (`status="received"`) before any processing.
4. If a submission with the same `(source, submission_uuid)` already exists → 200, `status="duplicate"`,
   nothing else happens.
5. Inside one transaction, fields are mapped using the `FormMapping`, validated, and written through the
   normal services.
6. On bad data: `status="rejected"`, error stored, 422 returned. Rejected submissions can be reprocessed
   with a management command.

Processing is synchronous inside the request. There is no task queue ([ADR 0004](adr/0004-no-task-queue.md)).

### Export to the lakehouse — planned, Phase 8

1. A management command, `export_lakehouse --date YYYY-MM-DD`, runs nightly (in production as a scheduled
   Cloud Run Job).
2. It reads rows changed on that date (or all rows with `--full`) through selectors.
3. It writes one Parquet file per entity to `EXPORT_URI`, partitioned as
   `<entity>/dt=YYYY-MM-DD/part-000.parquet`.
4. Participants are identified only by a pseudonymous `participant_key` (HMAC-SHA256 of the UUID).
   Names, national IDs and phone numbers are never exported.
5. Each entity's columns are defined in a versioned data contract in `docs/data-contracts/`.

## Environments

| Environment | How it runs | Database | Settings module |
|---|---|---|---|
| Local | Docker Compose: `app` container (Django runserver, source mounted) + `db` container | PostgreSQL 16 in Compose (host port 5433 by default) | `config.settings.local` |
| CI | GitHub Actions runner; tests run on the runner, then `docker build` (no push) | `postgres:16` service container | `config.settings.test` |
| Production | Google Cloud Run service (web) and Cloud Run Jobs (migrations, export); Cloud Scheduler triggers jobs; images in Artifact Registry; secrets in Secret Manager | Neon serverless Postgres ([ADR 0005](adr/0005-serverless-postgres.md)) | `config.settings.production` |

An on-premise path (Docker Compose on a single VM) will also be documented in `docs/DEPLOYMENT.md` in
Phase 9. The application image is the same in every environment; only environment variables differ. See
[CONFIGURATION.md](CONFIGURATION.md).
