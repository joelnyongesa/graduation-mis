# Architecture

## Purpose

Graduation MIS records the delivery of a poverty-graduation programme (enrolment, seed capital, mentoring,
savings groups) and measures household progress against configurable graduation criteria. It must be simple
enough for a government ICT team with moderate Django skills to deploy, run and support.

This document describes the system as it stands in **Phase 4** and marks what is planned for later phases.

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

In Phase 5 the Django admin, `/healthz`, PostgreSQL, the `seed_demo` command, the permission layer, the
livelihoods and monitoring domain with the graduation engine, and the read-only REST API (`/api/v1/`, ADR 0013)
exist, as do Kobo/ODK ingestion (Phase 6), the dashboard (Phase 7) and the lakehouse export (Phase 8).

## Modular monolith

The system is one Django project deployed as one container image. It is split into apps with clear
boundaries. See [ADR 0001](adr/0001-modular-monolith.md).

| App | Responsibility | Status |
|---|---|---|
| `core` | `User`, `TimeStampedModel`, `BaseModel`, health check; `Programme` (configuration), `AdminArea` (geography tree), `ProgrammeMembership` (roles), `CodeSequence` (human-readable codes); eligibility-questions validation; `seed_demo`. Permission layer: `permissions.py` (capability matrix), `selectors.py` (area-subtree scoping), `masking.py` (identity masking), `suppression.py` (small-number suppression) | **Exists (Phases 1–3)** |
| `participants` | `Cohort`, `Household`, `Participant`, `ParticipantIdentity`, `ConsentRecord`; household registration with eligibility scoring; enrolment with consent; scoped selectors (`households_for_user`, `participants_for_user`, masked identity, participant counts); audited `reveal_identity` | **Exists (Phases 2–3)** |
| `livelihoods` | `Business` (1 to 3 owners via `BusinessOwner`), `Disbursement` (numbered tranches; recorded, never paid), `SavingsGroup`, `SavingsGroupMembership` (open while `left_on` is empty), `SavingsEntry`; services to register a business, set its status, record a disbursement, form a group, add and remove members, and record savings entries; scoped selectors (`businesses_for_user`, `disbursements_for_user`, `savings_groups_for_user`) | **Exists (Phase 4)** |
| `monitoring` | `OutcomeSurvey`, `GraduationCriterion` (configuration, edited in the admin), `MentorVisit` (fixed checklist), `GraduationRecord`; services `record_outcome_survey`, `record_mentor_visit`; graduation engine in `graduation.py` (`evaluate_household`, `graduate_household`; see [GRADUATION.md](GRADUATION.md) and [ADR 0012](adr/0012-graduation-engine-and-record.md)); scoped selectors (`mentor_visits_for_user`, `outcome_surveys_for_user`, `graduation_result_for_user`) | **Exists (Phase 4)** |
| `integrations/kobo` | Webhook, `RawSubmission`, `FormMapping`, processors | Phase 6 (ADR 0014) |
| `integrations/export` | Lakehouse export, data contracts ([ADR 0017](adr/0017-lakehouse-export-and-exit-flow.md)) | Phase 8 |
| `api` | v1 routers, serializers, viewsets (thin), API keys, access, errors, throttling | Phase 5 (ADR 0013) |
| `dashboard` | Server-rendered HTMX views and templates | Phase 7 (ADR 0015) |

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

## Permissions and scoping

Access is decided in two places, and nowhere else. See
[ADR 0010](adr/0010-role-based-permissions.md) and [ADR 0011](adr/0011-small-number-suppression.md).

```mermaid
flowchart TD
    Req["Request (user, programme)"] --> Cap{"require() / has_capability()<br/>capability matrix"}
    Cap -->|no membership or role lacks it| Deny["PermissionDenied / nothing returned"]
    Cap -->|allowed| Sel["selector *_for_user<br/>programme filter + Field Mentor area subtree"]
    Sel --> Out{"What is shown"}
    Out -->|records| Mask["identity masked to last 3 characters"]
    Out -->|Government Viewer aggregates| Sup["small-number suppression"]
```

1. **May this role do this at all?** `apps/core/permissions.py` holds the matrix from SPEC.md §7 as plain
   data: a `Capability` enum and `ROLE_CAPABILITIES` (role → set of capabilities). `get_membership()` finds
   the user's `ProgrammeMembership`. `has_capability()` returns `True` or `False`; `require()` returns the
   membership or raises `PermissionDenied`.
   - **Deny by default.** There is no access when the user is anonymous or inactive, the programme is
     inactive, or the user has no membership in the programme.
   - **Superusers are not special.** A superuser without a membership is denied like anyone else.
   - Memberships are not cached, so a change in the admin takes effect on the next request.
2. **Which records?** Selectors named `*_for_user(user, programme)` (for example
   `participants.selectors.households_for_user`) always filter by programme. For area-scoped roles (Field
   Mentor) they also keep only records whose area is one of the mentor's areas or lies anywhere below one.
   `core.selectors.area_subtree_q` builds this as one query with one `OR` per tree level (at most six); there
   is no extra column to keep in sync. A record outside the user's scope is simply not returned, so views can
   answer 404 rather than 403.
   - **Businesses have no area of their own.** A business is in a Field Mentor's scope if **any owner's
     household** lies in the mentor's area subtree (`owners__household__area`). Disbursements and mentor
     visits follow their business. A business whose owners live in two areas is visible to the mentors of
     both. `monitoring.services.business_in_mentor_scope` applies the same rule before a mentor may record a
     visit. Savings groups do have an area and are scoped by it. See
     [ADR 0012](adr/0012-graduation-engine-and-record.md).
3. **How much detail?**
   - **Masking.** `core.masking.mask_value` shows only the last three characters of a national ID or phone
     number (`•••••123`); a value of three characters or fewer is hidden completely (`•••`).
     `participants.selectors.masked_identity_for_user` returns masked values to roles with
     `VIEW_IDENTITY_MASKED`.
   - **Reveal.** `participants.services.reveal_identity` returns one full value. It requires
     `REVEAL_IDENTITY` and the participant in the user's scope, and writes an audit-log `access` entry (user,
     participant, field — never the value) before returning it.
   - **Suppression.** `core.suppression.suppress` is a pure function applied to every aggregate a Government
     Viewer sees, for example `participants.selectors.participant_counts_for_user`. Other roles get exact
     counts within their scope.

Templates and serializers never decide access. The API (Phase 5) checks access in `apps/api/access.py`
(`READ_API`, programme-wide roles only, or a programme-bound API key) before its selectors run (ADR 0013).
Dashboard views (Phase 7) call `dashboard.access.access()` (one capability per view) and the `*_for_user`
selectors (ADR 0015).

## Request flow

### Web request (dashboard and admin)

1. The browser sends an HTTPS request. In production, Cloud Run terminates TLS and forwards the request
   with `X-Forwarded-Proto: https`; Django trusts this header (`SECURE_PROXY_SSL_HEADER`).
2. `gunicorn` passes the request to Django (WSGI, `config.wsgi`).
3. Middleware runs: security (HTTPS redirect, HSTS), whitenoise (static files), sessions, CSRF,
   authentication, and the audit log middleware (records the signed-in user as the actor of any change).
4. The URL router (`config/urls.py`) selects the view.
5. The view checks permissions, calls a selector or service, and renders a template. For the dashboard, an
   HTMX request (`HX-Request` header) gets only the changed fragment, for example a filtered table; any
   other request gets the full page, so every page reads without JavaScript.
6. Logs go to stdout (JSON in production). Logs carry IDs and codes, never personal data.

### Health check (`GET /healthz`)

1. Accepts `GET` and `HEAD` only. No authentication. Returns no programme data.
2. Exempt from the HTTPS redirect, so platform probes over plain HTTP get a real answer, not a 301.
3. Runs a trivial query against the database.
4. Returns `200 {"status": "ok", "db": "ok", "version": "<GIT_SHA>"}`, or
   `503 {"status": "error", "db": "error", "version": "<GIT_SHA>"}` if the database is unreachable.
5. `version` is the `GIT_SHA` environment variable, set at image build time (`--build-arg GIT_SHA=…`).
   It is `dev` when not set.

### API request (`GET /api/v1/<resource>/`)

1. **Authentication:** `ApiKeyAuthentication` checks an `Authorization: Api-Key <key>` header against the
   stored hash; without that header, session authentication is tried. A bad key is a 401.
2. **Access** (`CanReadApi`): a key reads its own programme; a signed-in user names one with
   `?programme=<code>` and needs `READ_API` there with a programme-wide role. Otherwise 401/403.
3. **Throttle:** `API_THROTTLE_RATE` per key or user (429 when exceeded).
4. **Read:** the viewset passes the programme to its selector in `apps/api/selectors.py`, applies
   `django-filter` filters (`updated_since`, `area`, `cohort`, `status`, …) and paginates (50, max 200).
5. **Serialize:** explicit field lists; never names, national ID, phone, eligibility answers or visit notes.
6. **Errors** from any step use `{"error": {"code", "message", "details"}}`.

The OpenAPI schema is at `/api/v1/schema/` and Swagger UI at `/api/v1/docs/` (sign-in required in
production). See [ADR 0013](adr/0013-api-v1.md).

## Data flows

### Ingestion from KoboToolbox/ODK (Phase 6, ADR 0014)

Store first, then process. See [ADR 0006](adr/0006-raw-submission-store-then-process.md).

1. Kobo POSTs a submission to `/api/v1/integrations/kobo/<form_slug>/` with an `X-Ingest-Token` header.
   Unknown or inactive form → 404.
2. The token is hashed and compared with the stored hash in constant time. Wrong or missing token → 401.
   A body that is not a JSON object → 400. Nothing is stored in these cases.
3. The payload is saved as a `RawSubmission` (`status="received"`) before any processing.
4. If a submission with the same `(source, submission_uuid)` already exists → 200, `status="duplicate"`,
   nothing else happens.
5. Inside one transaction, fields are mapped using the `FormMapping`, validated, and written through the
   normal services.
6. On bad data: `status="rejected"`, error stored per field, 422 returned, and every write rolls back.
   Rejected submissions are reprocessed with `manage.py reprocess_submissions --status rejected` or the
   admin action, after fixing the cause (for example a missing area code).
7. After a successful enrolment, names, national ID and phone in the stored payload are replaced with
   `[redacted]`. Code: `apps/integrations/kobo/` (`services.ingest`, `processors.PROCESSORS`).

Processing is synchronous inside the request. There is no task queue ([ADR 0004](adr/0004-no-task-queue.md)).

### Export to the lakehouse (Phase 8, [ADR 0017](adr/0017-lakehouse-export-and-exit-flow.md))

1. A management command, `export_lakehouse [--date YYYY-MM-DD] [--full]`, runs nightly (in production as a
   scheduled Cloud Run Job, Phase 9). The default date is yesterday in UTC.
2. It reads the rows whose `updated_at` falls on that date (or all rows with `--full`), one query per
   entity, taking only the columns its contract lists (`apps/integrations/export/contracts.py`).
3. It writes one Parquet file per entity to `EXPORT_URI`, partitioned as
   `<entity>/dt=YYYY-MM-DD/part-000.parquet`.
4. Participants are identified only by a pseudonymous `participant_key` (HMAC-SHA256 of the UUID).
   Names, national IDs, phone numbers, eligibility answers, visit notes and user references are never
   exported.
5. Each entity's columns are defined in a versioned data contract in
   [docs/data-contracts/](data-contracts/README.md); a test checks the documents match the code.
6. A day with no changes still writes empty files; a re-run replaces the day's files.

## Environments

| Environment | How it runs | Database | Settings module |
|---|---|---|---|
| Local | Docker Compose: `app` container (Django runserver, source mounted) + `db` container | PostgreSQL 16 in Compose (host port 5433 by default) | `config.settings.local` |
| CI | GitHub Actions runner; tests run on the runner, then `docker build` (no push) | `postgres:16` service container | `config.settings.test` |
| Production | Google Cloud Run service (web) and Cloud Run Jobs (migrations, export); Cloud Scheduler triggers jobs; images in Artifact Registry; secrets in Secret Manager | Neon serverless Postgres ([ADR 0005](adr/0005-serverless-postgres.md)) | `config.settings.production` |

An on-premise path (Docker Compose on a single VM) will also be documented in `docs/DEPLOYMENT.md` in
Phase 9. The application image is the same in every environment; only environment variables differ. See
[CONFIGURATION.md](CONFIGURATION.md).
