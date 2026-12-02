# Project specification — Graduation MIS

This file is the source of truth for how this project is built.
If a change conflicts with this file, record why before writing code. If something is not covered here,
choose the simplest option consistent with this file, then record the decision as an ADR (see §14).

---

## 1. What this project is

A **Management Information System (MIS) for poverty-graduation programmes**. A graduation programme moves
extremely poor households out of poverty through a sequenced package: targeting and enrolment, seed capital
paid in tranches, business training, mentoring visits, and Business Savings Groups (BSGs). Progress is measured
through baseline, midline and endline surveys and judged against graduation criteria.

This is an **independent portfolio project** built by Joel Nyongesa. It is not affiliated with, endorsed by,
or branded as any real organisation. It uses **only synthetic (fake) data**.

### What the project must demonstrate (every decision serves these)

1. **Core vs configurable vs country-specific design.** One codebase serves two demo programmes ("Kenya" and
   "Kaduna, Nigeria") that differ only through configuration.
2. **Safe integrations.** Idempotent inbound ingestion from field data-collection tools (KoboToolbox/ODK) and a
   documented outbound export to an analytics platform (a "lakehouse" feed).
3. **Engineering discipline.** Tests, CI/CD, controlled releases, rollback, monitoring.
4. **Handover readiness.** A government ICT team with moderate Django skills could deploy, run and support it
   from the documentation alone.
5. **Data protection.** Aligned with the principles of the Kenya Data Protection Act, 2019: consent, data
   minimisation, role-limited access, audit trail, and anonymisation on exit.

### Non-goals (do not build these)

- No microservices. No message brokers. No Celery or Redis.
- No React, Next.js, Vue or any separate frontend codebase or SPA.
- No mobile app. Field data comes in through KoboToolbox/ODK.
- No real payments integration. Disbursements are recorded, not executed.
- No multi-tenancy beyond the `Programme` model described below.
- No machine learning or AI features.

---

## 2. Owner and working agreement

The owner (Joel) must be able to explain and defend **every line** in a technical interview, including live
coding. So:

1. **Plan before code.** Each phase (§16) starts with a short written plan (models, files and tests) that is
   agreed before implementation.
2. **Small, reviewable changes.** One concern per change. Aim for diffs under ~300 lines. Never mix a refactor
   with a feature.
3. **Explain every change.** Each commit or pull request says what changed, why, and what trade-off was made.
4. **Owner-written modules.** For `apps/core/permissions.py` and `apps/integrations/kobo/`, the **tests** and a
   short design note come **first**, in their own commit; the implementation follows in a separate commit.
5. **No new dependency** outside §4 without a recorded reason and the alternative of not adding it.
6. **Never call a change done without running** `make check` (lint, type-check, tests) and recording the result.
7. **Docs move with code.** A change that alters behaviour, configuration, deployment or an API updates the
   relevant doc in the same change.
8. **Never invent facts about real organisations, laws or standards.** If unsure, write `TODO(verify): …`.

---

## 3. Glossary (use these exact terms in code, UI and docs)

| Term | Meaning | Code name |
|---|---|---|
| Programme | One graduation programme in one country/region, with its own configuration | `Programme` |
| Cohort | A group of participants enrolled together, sharing a timeline | `Cohort` |
| Household | The unit of poverty measurement | `Household` |
| Participant | The enrolled person (usually one per household) | `Participant` |
| Admin area | A node in the programme's geography tree (e.g. County, LGA, Village) | `AdminArea` |
| Consent | Recorded informed consent to collect and process data | `ConsentRecord` |
| Business | A micro-enterprise started by participants (1–3 participants per business) | `Business` |
| BSG | Business Savings Group: members save and lend to each other | `SavingsGroup` |
| Disbursement | One tranche of seed capital recorded against a business | `Disbursement` |
| Mentor visit | A field mentor's visit to a business, with a checklist | `MentorVisit` |
| Survey | Baseline, midline or endline outcome measurement for a household | `OutcomeSurvey` |
| Graduation criteria | Configurable rules a household must meet to graduate | `GraduationCriterion` |
| Raw submission | An inbound payload from Kobo/ODK, stored before processing | `RawSubmission` |

---

## 4. Tech stack (fixed)

| Concern | Choice |
|---|---|
| Language | Python 3.12 |
| Framework | Django 5.2 LTS |
| API | Django REST Framework, `drf-spectacular` (OpenAPI), `django-filter` |
| API auth | Session auth for the web UI; `djangorestframework-api-key` for machine clients |
| Database | PostgreSQL 16 (`psycopg[binary]`) |
| Frontend | Django templates, `django-htmx`, HTMX, one stylesheet `static/css/app.css` (Field Ledger design system, ADR 0016), vendored WOFF2 fonts, CSS-only charts. **All front-end assets vendored** under `static/vendor/`; no CDNs (low-connectivity environments) |
| Audit | `django-auditlog` |
| Config | `django-environ` |
| Export | `pyarrow` (Parquet), `google-cloud-storage` (production only) |
| Server | `gunicorn`, `whitenoise` for static files |
| Dependency management | `uv` (`pyproject.toml` + `uv.lock`) |
| Lint/format | `ruff` (lint and format) |
| Types | `mypy` with `django-stubs` and `djangorestframework-stubs` |
| Tests | `pytest`, `pytest-django`, `factory_boy`, `Faker`, `pytest-cov` |
| Containers | Docker, Docker Compose |
| CI/CD | GitHub Actions |
| Hosting | Google Cloud Run (service + jobs), Cloud Scheduler, Artifact Registry, Secret Manager, Cloud Storage |
| Hosted DB | Serverless Postgres (Neon free tier) — **not Cloud SQL**, to keep idle cost near zero |

---

## 5. Repository layout

```
graduation-mis/
├── SPEC.md
├── README.md
├── CHANGELOG.md
├── Makefile
├── pyproject.toml
├── uv.lock
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .github/
│   ├── workflows/ci.yml
│   ├── workflows/deploy.yml
│   └── pull_request_template.md
├── config/
│   ├── settings/{base,local,test,production}.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── apps/
│   ├── core/          # Programme, AdminArea, User, roles, permissions, audit, health check
│   ├── participants/  # Household, Participant, ParticipantIdentity, ConsentRecord, Cohort
│   ├── livelihoods/   # Business, SavingsGroup, membership, savings/loan entries, Disbursement
│   ├── monitoring/    # MentorVisit, OutcomeSurvey, GraduationCriterion, graduation engine
│   ├── integrations/
│   │   ├── kobo/      # webhook, RawSubmission, FormMapping, processors
│   │   └── export/    # lakehouse export, data contracts
│   ├── api/           # v1 routers, serializers, viewsets (thin; logic lives in services)
│   └── dashboard/     # HTMX views and templates
├── templates/
├── static/
│   └── vendor/        # htmx.min.js, fonts/ (WOFF2), swagger-ui/
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT.md
│   ├── RUNBOOK.md
│   ├── DATA_PROTECTION.md
│   ├── CONFIGURATION.md
│   ├── data-contracts/
│   └── adr/
└── tests/             # mirrors apps/: tests/core/, tests/participants/, …
```

### Inside each app

```
apps/<app>/
├── models.py        # data and invariants only
├── services.py      # write operations / business logic (functions, not classes, unless state is needed)
├── selectors.py     # read queries, always permission-scoped
├── admin.py
├── migrations/
└── apps.py
```

**Rule:** views, serializers and management commands call `services` and `selectors`. They never contain
business logic or raw ORM queries beyond the trivial.

---

## 6. Data model

General rules for **all** models:

- Primary key: `id = UUIDField(primary_key=True, default=uuid4, editable=False)`.
- Every model has `created_at` and `updated_at` (`auto_now_add` / `auto_now`) via an abstract `TimeStampedModel` in `apps/core/models.py`.
- Every programme-scoped model has a non-null `programme` FK (directly or via a required parent) so permission scoping is always possible.
- Money: `DecimalField(max_digits=14, decimal_places=2)`. **Never float.** Currency comes from `Programme.currency`.
- Enumerations: `models.TextChoices`.
- Human-readable codes where users need them: `<COUNTRY>-<YEAR>-<6-digit sequence>`, e.g. `KEN-2026-000123`. Generated in a service, unique per programme.
- All timestamps stored in UTC (`USE_TZ = True`); displayed in `Programme.timezone`.
- Register every model with `auditlog`, except `RawSubmission` (it is itself a log).
- Add DB constraints (`UniqueConstraint`, `CheckConstraint`) for every invariant listed below. Validation in code alone is not enough.

### 6.1 `core`

**`Programme`**
- `name`, `code` (unique, e.g. `KEN-GRAD`), `country_code` (ISO 3166-1 alpha-2), `currency` (ISO 4217), `timezone` (IANA)
- `admin_level_names`: `ArrayField(CharField)` — e.g. Kenya `["County", "Sub-county", "Ward", "Village"]`; Kaduna `["State", "LGA", "Ward", "Community"]`
- `eligibility_questions`: JSON (validated against a schema in `apps/core/schemas.py`)
- `is_active`
- Config is edited in the Django admin and validated on save.

**`AdminArea`**
- `programme` FK, `parent` FK self (nullable for the top level), `level` (0-based int), `name`, `code`
- Constraint: `level` < `len(programme.admin_level_names)`; a child's level = parent level + 1. Unique `(programme, code)`.

**`User`** — custom user model from day one (`AUTH_USER_MODEL = "core.User"`), email as the username.

**`ProgrammeMembership`** — `user`, `programme`, `role` (see §7), `areas` (M2M to `AdminArea`; required for Field Mentor). Unique `(user, programme)`.

### 6.2 `participants`

**`Cohort`** — `programme`, `name`, `start_date`, `end_date`. Constraint: `end_date > start_date`.

**`Household`** — `programme`, `code`, `area` (FK `AdminArea`, must be the lowest level), `size` (positive int), `eligibility_answers` (JSON, validated against `programme.eligibility_questions`), `eligibility_score` (computed in a service).

**`Participant`**
- `household` (FK), `cohort` (FK), `code`, `first_name`, `last_name`, `sex` (choices), `year_of_birth`, `status` (`enrolled`, `active`, `graduated`, `exited`), `exit_reason` (nullable), `anonymised_at` (nullable)
- Cannot be created without a valid `ConsentRecord` (enforced in `participants.services.enrol_participant`).

**`ParticipantIdentity`** — one-to-one with `Participant`; holds `national_id` and `phone_number`. Kept separate so the sensitive fields can be access-restricted, excluded from exports and anonymised cleanly.

**`ConsentRecord`** — `participant`, `consent_version`, `obtained_at`, `obtained_by` (User), `method` (`verbal_recorded`, `signed`, `thumbprint`), `withdrawn_at` (nullable). Withdrawal triggers the exit-and-anonymise flow (§8).

### 6.3 `livelihoods`

**`Business`** — `programme`, `code`, `name`, `type` (choices: `retail`, `livestock`, `agriculture`, `services`, `other`), `start_date`, `status` (`active`, `struggling`, `closed`), M2M `owners` → `Participant` via `BusinessOwner`. Constraint (service-level, tested): 1–3 owners, all in the same programme.

**`Disbursement`** — `business`, `tranche_number` (1, 2…), `amount`, `disbursed_on`, `recorded_by`. Unique `(business, tranche_number)`. `amount > 0`.

**`SavingsGroup`** — `programme`, `code`, `name`, `area`, `formed_on`, M2M `members` → `Participant` via `SavingsGroupMembership` (`joined_on`, `left_on`).

**`SavingsEntry`** — `group`, `member`, `entry_type` (`saving`, `loan_issued`, `loan_repaid`), `amount`, `entry_date`. `amount > 0`.

### 6.4 `monitoring`

**`MentorVisit`** — `business`, `mentor` (User), `visited_on`, `checklist` (JSON: fixed keys defined in code), `notes`. One visit per business per day (unique constraint).

**`OutcomeSurvey`** — `household`, `round` (`baseline`, `midline`, `endline`), `conducted_on`, `monthly_income`, `monthly_savings`, `asset_value`, `food_secure` (bool), `children_in_school` (bool, nullable). Unique `(household, round)`.

**`GraduationCriterion`** — `programme`, `metric` (choices — the whitelist below), `operator` (`gte`, `lte`, `eq`, `is_true`), `value` (Decimal, nullable for `is_true`), `is_active`.

Metric whitelist: `monthly_income`, `monthly_savings`, `asset_value`, `food_secure`, `children_in_school`,
`has_active_business`, `is_savings_group_member`.

**Graduation engine** (`monitoring/services.py: evaluate_household(household) -> GraduationResult`):
- Uses the household's **latest** survey plus live business and BSG data.
- Returns per-criterion pass/fail with the observed values. Pure function; no side effects.
- **Never** uses `eval`, `exec` or dynamic attribute access from user input. Metrics map to explicit functions in a dict.
- A separate service, `graduate_household`, applies the result and records who triggered it.

---

## 7. Roles and permissions

Roles are per programme (`ProgrammeMembership.role`). Superusers are for system administration only and are
not used in normal operation.

| Capability | Programme Admin | M&E Officer | Field Mentor | Government Viewer | API Client |
|---|---|---|---|---|---|
| Edit programme config | ✅ | ❌ | ❌ | ❌ | ❌ |
| Manage users/memberships | ✅ | ❌ | ❌ | ❌ | ❌ |
| View participant names | ✅ | ✅ | Own areas | ❌ | ❌ |
| View national ID / phone | ✅ (masked unless "reveal", which is audit-logged) | ✅ (same) | ❌ | ❌ | ❌ |
| Enrol participant | ✅ | ✅ | ❌ | ❌ | ❌ |
| Record mentor visit | ❌ | ❌ | Own areas | ❌ | ❌ |
| Record disbursement | ✅ | ✅ | ❌ | ❌ | ❌ |
| View dashboards | ✅ | ✅ | Own areas | Aggregates only | ❌ |
| Export CSV | ✅ | ✅ | ❌ | Aggregates only | ❌ |
| Read API | ✅ | ✅ | ❌ | ❌ | Scoped per key |
| Kobo ingestion endpoint | — | — | — | — | Ingest token only |

Rules:
- **Deny by default.** Every view and viewset declares its permission explicitly.
- **Scope in selectors, not templates.** All list queries go through `selectors.*_for_user(user, programme)`, which filters by programme and, for Field Mentors, by area subtree.
- **Aggregates for Government Viewer:** suppress any group with fewer than 5 participants (show "<5") so individuals cannot be re-identified.
- Masked display: national ID shows the last 3 characters only (`•••••123`).
- Tests (§11) must prove each ❌ in this table for at least one representative endpoint or view.

---

## 8. Data protection rules (non-negotiable)

1. **Synthetic data only.** Seed data is generated with Faker. Never commit, request or load real personal data.
2. **Minimisation.** Collect only fields in §6. Adding a personal-data field requires an ADR and an update to `DATA_PROTECTION.md`.
3. **No PII in logs.** Log IDs/codes, never names, national IDs or phone numbers. Add a logging filter that redacts known PII keys, and a test for it.
4. **No PII in URLs or query strings.** Use UUIDs or codes.
5. **Exports exclude identity fields.** Lakehouse exports use a pseudonymous `participant_key` (HMAC-SHA256 of the participant UUID with `EXPORT_PSEUDONYM_SECRET`). Names, national IDs and phone numbers are never exported.
6. **Audit.** All model changes are audit-logged. "Reveal national ID" is logged as an explicit event.
7. **Exit and anonymisation.** `participants.services.anonymise_participant(participant, reason)` replaces names with `ANONYMISED`, deletes the `ParticipantIdentity`, sets `anonymised_at`, and keeps the non-identifying programme data for statistics. Exposed as a management command and an admin action, with confirmation.
8. **Consent withdrawal** calls the exit flow, then anonymisation.
9. **Secrets** live only in environment variables / Secret Manager. `.env` is git-ignored; `.env.example` lists every variable with a dummy value.
10. `DATA_PROTECTION.md` maps each feature to the principle it serves. Mark claims about the law `TODO(verify)` unless a source is cited.

---

## 9. API conventions (`apps/api/`)

- Base path `/api/v1/`, `URLPathVersioning`. Breaking changes require `/api/v2/`, never a silent change to v1.
- Resources (read-only for v1 unless stated): `programmes`, `areas`, `cohorts`, `households`, `participants` (no identity fields, ever), `businesses`, `savings-groups`, `disbursements`, `mentor-visits`, `surveys`, `graduation-results`.
- Auth: API key header (`Authorization: Api-Key <key>`), each key bound to one programme.
- Pagination: page-number, default 50, max 200.
- Filtering via `django-filter`: `updated_since` (ISO 8601) on every resource, plus resource-specific filters (`cohort`, `area`, `status`).
- Error format (every error):
  ```json
  {"error": {"code": "validation_error", "message": "Human-readable summary", "details": {"field": ["problem"]}}}
  ```
- OpenAPI schema at `/api/v1/schema/`, Swagger UI at `/api/v1/docs/` (authenticated users only in production).
- Viewsets are thin: they call selectors for reads and services for writes.
- Throttling: per-key rate limit (configurable via env; default 120 requests/minute).

---

## 10. Integrations

### 10.1 Kobo/ODK inbound (`apps/integrations/kobo/`) — Joel-owned module (§2)

Endpoint: `POST /api/v1/integrations/kobo/<form_slug>/`

1. **Authenticate**: header `X-Ingest-Token` compared with `hmac.compare_digest` against the token for that `FormMapping`. Reject with 401 otherwise.
2. **Store first**: save a `RawSubmission` (`source="kobo"`, `form_slug`, `submission_uuid` from the payload's `_uuid` / `meta/instanceID`, `payload` JSON, `status="received"`) **before** any processing.
3. **Idempotency**: unique constraint on `(source, submission_uuid)`. A repeat returns **200** with `status="duplicate"` and does nothing else.
4. **Process** inside `transaction.atomic()`: map fields using the `FormMapping` (per programme: form slug → target entity + field-path mapping JSON), validate, then create or update via the normal services.
5. **On failure**: set `status="rejected"`, store `error_detail`, return **422** with the error format from §9. Never return 500 for bad data.
6. **Reprocess**: management command `reprocess_submissions --status rejected [--form <slug>]`.
7. Admin list view of `RawSubmission` with status filters, for L1/L2 support.

Supported forms in v1: `household_enrolment`, `mentor_visit`, `outcome_survey`. Provide sample payloads in `tests/fixtures/kobo/`.

### 10.2 Lakehouse export (`apps/integrations/export/`)

- Management command: `export_lakehouse --date YYYY-MM-DD` (default: yesterday in UTC).
- Writes one Parquet file per entity to `EXPORT_URI` (`file:///…` locally, `gs://bucket/prefix` in production), partitioned as `<entity>/dt=YYYY-MM-DD/part-000.parquet`.
- Incremental by `updated_at` for that date; `--full` for a full snapshot.
- Each entity has a data contract in `docs/data-contracts/<entity>.md`: columns, types, nullability, meaning, `schema_version`. Changing a contract bumps its version and updates `CHANGELOG.md`.
- Pseudonymised keys only (§8.5).
- In production this runs as a Cloud Run Job triggered nightly by Cloud Scheduler.

---

## 11. Testing

- Framework: `pytest` + `pytest-django` + `factory_boy`. One factory per model in `tests/factories.py` (or per app).
- Tests run against **PostgreSQL**, never SQLite (ArrayField and constraints must behave as in production).
- **Required test categories** (a phase is not done without these):
  1. Model constraints: each `UniqueConstraint`/`CheckConstraint` has a test proving it rejects bad data.
  2. Permissions: every ❌ in §7 for at least one representative view or endpoint, plus Field Mentor area scoping.
  3. Kobo ingestion: valid submission, duplicate, bad token, malformed payload, unknown form, reprocess.
  4. Graduation engine: each metric and operator, missing survey, edge values (exactly at threshold).
  5. Export: no identity columns ever appear; pseudonymous key is stable; incremental vs full.
  6. Data protection: anonymisation removes identity data; PII log filter redacts.
  7. Configuration: the same test suite passes for both the Kenya and Kaduna seeded programmes where relevant (parametrise).
- Coverage: ≥ 85% on `services.py`, `selectors.py`, `permissions.py` and `integrations/`. Coverage elsewhere is not a target.
- Test names describe behaviour: `test_field_mentor_cannot_view_households_outside_assigned_areas`.

---

## 12. Frontend (`apps/dashboard/`)

- Server-rendered Django templates. HTMX for partial updates (filters, tables, inline forms). No build step.
- The wireframes canvas is the design of record (ADR 0016); all styling lives in `static/css/app.css`.
- Pages: Login · Programme switcher · Overview dashboard (enrolled, active businesses, BSG savings total, disbursed total, graduation rate per cohort) · Households list/detail · Businesses list/detail · Savings groups list/detail · Mentor visit form · Raw submissions (admin-only support view).
- Charts: CSS bars rendered by the server from the same selectors, each with a table of the same figures.
- Accessibility: semantic HTML, labels on every input, keyboard-usable.
- Low bandwidth: pages work without JavaScript for reading; keep pages light.

---

## 13. Configuration and environments

Settings modules: `base.py` (shared), `local.py`, `test.py`, `production.py`, selected via `DJANGO_SETTINGS_MODULE`.

Every environment variable must be listed in `.env.example` and `docs/CONFIGURATION.md`:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django secret |
| `DJANGO_DEBUG` | `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated |
| `DATABASE_URL` | Postgres URL |
| `EXPORT_URI` | `file:///app/exports` or `gs://…` |
| `EXPORT_PSEUDONYM_SECRET` | HMAC secret for export keys |
| `API_THROTTLE_RATE` | e.g. `120/min` |
| `LOG_LEVEL` | `INFO` default |
| `SENTRY_DSN` | Optional |

Production settings: `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, HSTS, `SECURE_PROXY_SSL_HEADER` for Cloud Run, JSON logging to stdout.

Health check: `GET /healthz` returns `{"status": "ok", "db": "ok", "version": "<git sha>"}`; no auth; no data.

---

## 14. Documentation

| File | Contents |
|---|---|
| `README.md` | What it is (with the "independent, synthetic data" disclaimer), screenshots, 5-minute local quick start, links to the other docs |
| `docs/ARCHITECTURE.md` | Context diagram (Mermaid), app boundaries, request flow, data flow for ingestion and export |
| `docs/DEPLOYMENT.md` | Two paths: (1) Docker Compose on a single on-premise VM; (2) Google Cloud Run. Step by step, copy-pasteable |
| `docs/RUNBOOK.md` | Common incidents with symptoms → checks → fix; L1/L2 vs L3 escalation table; how to roll back; how to reprocess rejected submissions; how to restore the database |
| `docs/DATA_PROTECTION.md` | §8 mapped to features |
| `docs/CONFIGURATION.md` | Env vars; how to configure a new programme (admin levels, eligibility, graduation criteria, Kobo form mappings) |
| `docs/data-contracts/*.md` | One per exported entity |
| `docs/adr/NNNN-title.md` | Architecture Decision Records |

**ADR format:** Title · Status · Context · Decision · Consequences · Alternatives considered.

**Initial ADRs** (write in Phase 1):
- `0001-modular-monolith.md` — why not microservices
- `0002-server-rendered-htmx.md` — why not a SPA (maintainability by government ICT teams, low bandwidth, one codebase)
- `0003-programme-configuration-model.md` — core vs configurable vs country-specific
- `0004-no-task-queue.md` — scheduled jobs instead of Celery/Redis
- `0005-serverless-postgres.md` — cost when idle
- `0006-raw-submission-store-then-process.md` — idempotent ingestion

---

## 15. Git, CI/CD and releases

### Git
- Branches: `main` (always deployable), `feat/<short-name>`, `fix/<short-name>`, `docs/<short-name>`.
- Commits: Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`, `ci:`). Imperative mood. Small.
- Pull requests use the template: what/why, screenshots for UI, test evidence, docs updated (yes/no), migration (yes/no), rollback note.
- Never commit secrets, `.env`, exports or real data. Pre-commit hook runs `ruff` and blocks obvious secrets.

### CI (`.github/workflows/ci.yml`) — on every push and PR
1. `uv sync --frozen`
2. `ruff check` and `ruff format --check`
3. `mypy`
4. `python manage.py makemigrations --check --dry-run` (fails if migrations are missing)
5. `pytest --cov` with a Postgres 16 service container
6. `docker build`

### Deploy (`.github/workflows/deploy.yml`) — on tags `v*.*.*`
1. Authenticate to GCP with **Workload Identity Federation** (no JSON service-account keys).
2. Build and push the image to Artifact Registry, tagged with the version and git SHA.
3. Run migrations as a Cloud Run Job using the new image. Stop if it fails.
4. Deploy the Cloud Run service with the new image.
5. Smoke-test `GET /healthz`; on failure, route traffic back to the previous revision and fail the workflow.

### Releases
- Semantic versioning. `CHANGELOG.md` in Keep a Changelog format, updated in every user-facing change.
- **Migrations must be backward compatible** with the previous release (expand → migrate → contract) so rollback by revision is safe.
- Rollback procedure is documented in `RUNBOOK.md` and tested at least once (record the date in the runbook).

---

## 16. Build phases and acceptance criteria

Work strictly in order. Each phase ends with `make check` passing, docs updated and a tagged commit.

**Phase 1 — Foundation**
- Repo layout (§5), settings split, custom User, `TimeStampedModel`, Docker Compose (app + Postgres), Makefile, CI workflow, `/healthz`, initial ADRs, README quick start.
- ✅ `docker compose up` gives a working admin login; CI is green.

**Phase 2 — Core domain and configuration**
- `Programme`, `AdminArea`, `ProgrammeMembership`, all `participants` models, consent and enrolment service, admin screens, `seed_demo` management command creating both programmes (Kenya and Kaduna) with ~300 households each, geography, users for every role.
- ✅ Constraint tests pass; both programmes load from `seed_demo` with different admin-level names.

**Phase 3 — Permissions** (Joel-owned)
- Role model, selectors with scoping, masking, reveal-with-audit, Government Viewer aggregates with small-number suppression.
- ✅ Every ❌ in §7 has a passing test.

**Phase 4 — Livelihoods and monitoring**
- Businesses, disbursements, BSGs and entries, mentor visits, surveys, graduation criteria and engine.
- ✅ Graduation engine tests (§11.4) pass; results match a hand-checked example in the docs.

**Phase 5 — API v1**
- All resources from §9, API keys, throttling, OpenAPI docs, error format.
- ✅ Schema generates without warnings; permission tests cover the API.

**Phase 6 — Kobo ingestion** (Joel-owned)
- Everything in §10.1 with fixtures.
- ✅ All ingestion tests (§11.3) pass; a duplicate POST creates nothing.

**Phase 7 — Dashboard**
- Pages in §12 with HTMX filters and charts.
- ✅ Usable on a narrow mobile screen; Field Mentor sees only assigned areas.

**Phase 8 — Export and data protection**
- §10.2 export, anonymisation command, PII log filter, `DATA_PROTECTION.md`, data contracts.
- ✅ Export tests prove no identity columns; anonymisation test passes.

**Phase 9 — Deployment and operations**
- Deploy workflow, Cloud Run service + jobs, Cloud Scheduler, Neon database, Secret Manager, `DEPLOYMENT.md` (both paths), `RUNBOOK.md`, a tested rollback.
- ✅ Public demo URL with demo logins per role (listed in README); a 2-minute demo video linked in README.

---

## 17. Commands (Makefile)

| Command | Does |
|---|---|
| `make up` / `make down` | Start / stop Docker Compose |
| `make migrate` | Apply migrations |
| `make seed` | Run `seed_demo` (idempotent; `--reset` to wipe demo data) |
| `make test` | `pytest` |
| `make cov` | `pytest --cov` with report |
| `make lint` | `ruff check` + `ruff format --check` |
| `make fmt` | `ruff format` + `ruff check --fix` |
| `make type` | `mypy` |
| `make check` | `uv lock --check` + `lint` + `type` + `makemigrations --check` + `test` |
| `make export DATE=YYYY-MM-DD` | Run the lakehouse export locally |
| `make shell` | Django shell in the app container |

---

## 18. Coding standards

- Type hints on all functions in `services.py`, `selectors.py`, `permissions.py` and `integrations/`.
- Functions over classes unless state is needed. Keep functions short; extract helpers rather than nest deeply.
- Avoid N+1 queries: use `select_related` / `prefetch_related` in selectors; add a test using `django_assert_max_num_queries` for every list view.
- Database writes that touch more than one row run inside `transaction.atomic()`.
- No business logic in `save()` overrides, signals or templates. Signals only for audit and cache invalidation, if ever.
- No `print`; use `logging.getLogger(__name__)`.
- Docstrings on public services and selectors: one line on what, plus notable rules.
- User-facing strings wrapped for translation (`gettext_lazy`), even though only English ships in v1.
- Dates in the UI: `22 Nov 2026`. Money: currency code plus amount with thousands separators.

---

## 19. Definition of done (every change)

- [ ] Behaviour matches this file; any deviation recorded in an ADR
- [ ] `make check` passes locally and in CI
- [ ] Required tests for the area exist (§11)
- [ ] No PII in logs, URLs, exports or fixtures
- [ ] Docs and `CHANGELOG.md` updated
- [ ] Migrations are backward compatible
- [ ] Summary to Joel: what changed, why, the trade-offs, and anything to study

---

## 20. Never

- Never use real personal data, or names or logos of real organisations in the UI or seed data.
- Never commit secrets, `.env` files or service-account keys.
- Never use `eval`, `exec`, `pickle` on untrusted input, or raw SQL built with string formatting.
- Never disable CSRF, tests, lint rules or type checks to make something pass.
- Never add microservices, Celery/Redis, a SPA framework or a CDN-hosted asset.
- Never return identity fields (national ID, phone) through the API or exports.
- Never mark a phase complete with failing or skipped tests.
