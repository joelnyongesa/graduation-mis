# Configuration

All configuration comes from environment variables. The same container image runs in every environment;
only the variables change. Secrets are never committed to the repository.

## How the settings module is chosen

Django reads `DJANGO_SETTINGS_MODULE` to decide which settings file to load.

| Module | Used for | Default when |
|---|---|---|
| `config.settings.local` | Local development | `manage.py` is run without `DJANGO_SETTINGS_MODULE` |
| `config.settings.test` | Automated tests and the CI migrations check | `pytest` (set in the pytest configuration) |
| `config.settings.production` | Cloud Run and on-premise servers | The WSGI entry point (`config/wsgi.py`, used by gunicorn) |

All three import shared values from `config.settings.base`.

To override, set the variable before running a command, for example:

```sh
DJANGO_SETTINGS_MODULE=config.settings.production uv run python manage.py check --deploy
```

On Windows PowerShell: `$env:DJANGO_SETTINGS_MODULE = "config.settings.production"`.

## The `.env` file

- Only `config.settings.local` reads a `.env` file. Test and production settings never read it.
- Create it with `cp .env.example .env` (Windows: `copy .env.example .env`).
- A real environment variable always wins over the same name in `.env`.
- `.env` is git-ignored. Never commit it. `.env.example` lists every variable with a dummy value.
- In production, set variables on the platform (Cloud Run service settings, with secrets from Secret
  Manager) or in the server's environment.

## Environment variables

"Required" means required in production. Local settings provide safe development defaults.

| Variable | Required | Default | Used by | Introduced in | Purpose |
|---|---|---|---|---|---|
| `DJANGO_SECRET_KEY` | Yes (production) | local: a fixed insecure development key; test: fixed, ignores the variable | Django | Phase 1 | Signs sessions, CSRF tokens and other security values. Use a long random string (50+ characters). |
| `DJANGO_DEBUG` | No | `False` in production, `True` in local; test always `False` | Django | Phase 1 | Debug mode. Must be `False` in production. |
| `DJANGO_ALLOWED_HOSTS` | Yes (production) | local: `localhost,127.0.0.1`; test: fixed | Django | Phase 1 | Comma-separated host names the app will serve, e.g. `mis.example.org`. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | No | Empty | Django | Phase 1 | Comma-separated origins with scheme, e.g. `https://mis.example.org`. Needed when served behind a proxy on a custom domain. |
| `DATABASE_URL` | Yes (production) | local and test: `postgres://graduation_mis:graduation_mis@localhost:5433/graduation_mis` (the Compose Postgres) | Django | Phase 1 | Postgres connection URL, e.g. `postgres://user:password@host:5432/dbname`. If you change `POSTGRES_HOST_PORT`, change the port here too. |
| `LOG_LEVEL` | No | `INFO` | Logging | Phase 1 | Log level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. |
| `GIT_SHA` | No | `dev` | `/healthz` | Phase 1 | Version shown by the health check. Set at image build with `docker build --build-arg GIT_SHA=<sha> …`. |
| `POSTGRES_HOST_PORT` | No | `5433` | Docker Compose only | Phase 1 | Host port for the Compose Postgres. Default avoids clashing with a local Postgres on `5432`. |
| `EMAIL_URL` | Yes (production) | `consolemail://` (prints to the log) | Password reset | Phase 7 | Where password-reset emails go, e.g. `smtp+tls://user:password@smtp.example.org:587`. |
| `DEFAULT_FROM_EMAIL` | No | `Graduation MIS <noreply@example.org>` | Password reset | Phase 7 | Sender address of password-reset emails. |
| `API_THROTTLE_RATE` | No | `120/min` | API | Phase 5 | Rate limit per API key (or per signed-in user), for example `120/min` or `5000/hour`. Counted per server process (ADR 0013). |
| `EXPORT_URI` | Yes (when exporting) | — | Lakehouse export | Phase 8 | Where `export_lakehouse` writes Parquet files: `file:///app/exports` (Compose: the git-ignored `./exports` folder) or `gs://bucket/prefix`. Empty: the command refuses to run. |
| `EXPORT_PSEUDONYM_SECRET` | Yes (when exporting) | — | Lakehouse export | Phase 8 | HMAC secret for the pseudonymous `participant_key`, at least 32 characters (shorter: the command refuses to run). Keep it stable: changing it changes every key. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `SENTRY_DSN` | No | Empty | Nothing yet | Reserved (SPEC.md §13) | **Not read by the app.** Using it needs the `sentry-sdk` library, which is not installed. Errors go to the logs (Cloud Logging on Cloud Run, `docker compose logs` on a VM). |
| `DEMO_MODE` | No | `False` | `seed_demo`, login page | Phase 2 (`seed_demo`); login page Phase 7 | When `True`, `seed_demo` gives the demo accounts (one per role) a usable password; when `False` they are created without one and cannot sign in. From Phase 7 the login page also shows demo buttons. See [ADR 0007](adr/0007-demo-mode.md). Never enable on a real deployment. |
| `DEMO_USER_PASSWORD` | Yes (when `DEMO_MODE=True`) | — | `seed_demo` | Phase 2 | Password given to the demo accounts. Must pass Django's password validators, or `seed_demo` stops with an error. |

### VM deployment only (`deploy/compose/.env`)

Read by `deploy/compose/docker-compose.prod.yml`, not by Django. The production file also holds the
Django variables above. See [DEPLOYMENT.md](DEPLOYMENT.md), path 1.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `APP_VERSION` | Yes | — | Image tag to run (`graduation-mis:<APP_VERSION>`). Changed by `deploy/compose/upgrade.sh`. |
| `POSTGRES_PASSWORD` | Yes | — | Password of the Compose database. Letters and digits only: it is placed inside `DATABASE_URL`, which the Compose file builds. |
| `SITE_ADDRESS` | Yes | — | Host name Caddy serves, without scheme or port, e.g. `mis.example.org`. |
| `CADDY_TLS` | No | Empty (Let's Encrypt) | `tls internal` for Caddy's own certificate authority (intranet or local test), or `tls <cert> <key>` for the organisation's certificate. |
| `HTTP_PORT` | No | `80` | Host port for HTTP (redirects to HTTPS, and Let's Encrypt checks). |
| `HTTPS_PORT` | No | `443` | Host port for HTTPS. |

The Cloud Run path sets the Django variables on the service and jobs instead; secrets come from Secret
Manager (DEPLOYMENT.md, path 2).

### Production-only behaviour (not configurable by variables)

`config.settings.production` always enables:

- `SECURE_SSL_REDIRECT` (HTTP → HTTPS), except `/healthz` and `/health`, so platform probes work.
- `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE`.
- HSTS for 30 days, without subdomains and without preload. Increase only once HTTPS is stable on the
  domain.
- `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`, because Cloud Run terminates TLS.
- JSON logs to stdout.
- Static files served by whitenoise with compressed, hashed (manifest) file names.

Check a production configuration with the command below. It needs the three required
production variables (`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DATABASE_URL`) set in the
environment first; without them it stops with an error naming the missing variable.

```sh
uv run python manage.py check --deploy --settings=config.settings.production
```

## Configuring a new programme

Programmes are configured in the Django admin, not in code. See
[ADR 0003](adr/0003-programme-configuration-model.md). Work in this order: programme, then admin areas from
the top down, then memberships. The admin validates every save; an invalid value is shown next to its field
and nothing is saved.

1. **Programmes → Add**: fill in the fields below, including the eligibility questions.
2. **Admin areas → Add**: create the top level first, then each lower level.
3. **Programme memberships → Add**: give each user a role; assign areas to Field Mentors.

### Programme fields

| Field | Example | Rules |
|---|---|---|
| Name | `Kenya Graduation Programme` | Free text, up to 150 characters. |
| Code | `KEN-GRAD` | Unique across programmes, up to 30 characters. |
| Code prefix | `KEN` | Exactly three capital letters, unique across programmes. Starts every household and participant code (see [Human-readable codes](#human-readable-codes) and [ADR 0009](adr/0009-human-readable-codes.md)). |
| Country code | `KE` | Two capital letters (ISO 3166-1 alpha-2). Only the format is checked, not that the country exists. |
| Currency | `KES` | Three capital letters (ISO 4217). Only the format is checked. |
| Time zone | `Africa/Nairobi` | An IANA time zone name. Dates are shown in this time zone, and code years follow it. |
| Admin level names | `County,Sub-county,Ward,Village` | See [Admin levels](#admin-levels). |
| Eligibility questions | JSON | See [Eligibility questions](#eligibility-questions). |
| Active | ticked | Untick to retire a programme without deleting its data. |

The format rules for code prefix, country code, currency and number of levels are also database
constraints, so they hold even outside the admin.

### Admin levels

`admin_level_names` lists the programme's geography levels **from the top down**, separated by commas in the
admin form. The demo programmes use:

| Programme | Admin level names |
|---|---|
| Kenya | `County,Sub-county,Ward,Village` |
| Kaduna, Nigeria | `State,LGA,Ward,Community` |

Rules:

- Between 1 and 6 levels.
- Names cannot be blank and must differ from each other (ignoring capital letters).
- Do not put a comma inside a level name; the comma separates levels.
- You can add a level at the bottom at any time.
- You cannot remove a level that already has areas. Move or delete those areas first.

#### Adding admin areas

Create areas **from the top down** in **Admin areas → Add**. Each area has a programme, a parent, a level, a
name and a code.

- **Level** is a number counted from 0. In Kenya: `0` = County, `1` = Sub-county, `2` = Ward, `3` = Village.
- A **top-level** area (level 0) has no parent. Every other area must have a parent.
- An area's level must be exactly **one below its parent's** level, and the parent must be in the **same
  programme**.
- The level cannot be deeper than the programme has levels.
- **Code** must be unique within the programme (for example `KE-047-02`). Areas in different programmes may
  reuse a code.
- Two areas with the same parent cannot have the same name, and neither can two top-level areas in one
  programme.

Households are always placed in a **lowest-level** area (a Village or Community in the demo programmes).

The level, parent and programme rules involve more than one row, so the application checks them (on save in
the admin, and in the services), not the database. See
[ADR 0008](adr/0008-cross-row-invariants-in-application-code.md).

### Roles and areas

A **Programme membership** gives one user one role in one programme. A user can belong to several
programmes, but has only one membership (one role) per programme. Without a membership, a user sees no data
in that programme.

The four roles, in short (the full table is in SPEC.md §7; how it is enforced is in
[ADR 0010](adr/0010-role-based-permissions.md)):

| Role | What it can do | Areas |
|---|---|---|
| Programme Admin | Edit programme configuration and memberships; see participant names and masked identity data, and reveal it (audit-logged); enrol participants; record disbursements; graduate households ([GRADUATION.md](GRADUATION.md)); dashboards, CSV export and read API | Not used |
| M&E Officer | Same as Programme Admin, except editing configuration and memberships | Not used |
| Field Mentor | See participant names and record mentor visits, in their own areas only; dashboards for their own areas. No identity data | **Required**: at least one area |
| Government Viewer | Dashboards and exports of aggregates only, with small groups shown as "<5" ([ADR 0011](adr/0011-small-number-suppression.md)). No names, no identity data | Not used |

API clients (machine access with an API key) arrive in Phase 5.

#### Giving a user access

1. Create the user (**Users → Add**), if they do not exist yet.
2. Go to **Programme memberships → Add**.
3. Choose the user, the programme and the role.
4. For a **Field Mentor**, select at least one area. Every area must belong to the same programme.
5. Save. The change takes effect on the user's next request; nothing is cached.

To change a role, edit the membership. To remove access, delete the membership. All three are audit-logged.

#### How Field Mentor areas work

A Field Mentor sees an assigned area **and everything below it**. For example, a mentor assigned to a Ward
sees every Village in that Ward, and the households in them. A mentor assigned to two Wards sees both. There
is no need to assign each Village separately. Records in other areas are not shown at all.

#### Superusers

Superusers are for system administration in the Django admin. They are **not** given access to programme
data automatically. A superuser who needs to see a programme's data must be given a membership like anyone
else.

#### Inactive users and programmes

- A user whose **Active** box is unticked gets no access to any programme, whatever their memberships.
- A programme whose **Active** box is unticked gives no access to anyone, whatever their role. Its data is
  kept.

Tick the box again to restore access; the memberships are still there.

### Eligibility questions

`eligibility_questions` is a JSON document holding the targeting questions used to score a household when it
is registered. Each question carries points; a household's **eligibility score** is the total of its points.

Example (abridged from the Kenya demo configuration in `apps/core/demo_data.py`):

```json
{
  "questions": [
    {
      "key": "no_livestock",
      "label": "Household owns no livestock",
      "type": "boolean",
      "points": 3
    },
    {
      "key": "meals_per_day",
      "label": "Meals the household ate yesterday",
      "type": "choice",
      "options": [
        {"value": "one", "label": "One or none", "points": 3},
        {"value": "two", "label": "Two", "points": 1},
        {"value": "three_plus", "label": "Three or more", "points": 0}
      ]
    }
  ]
}
```

A household's answers to these questions look like this:

```json
{"no_livestock": true, "meals_per_day": "two"}
```

#### Question types and scoring

| Type | Answer | Points scored |
|---|---|---|
| `boolean` | `true` or `false` | The question's `points` when the answer is `true`; 0 when `false`. |
| `choice` | One option's `value` | The chosen option's `points`. |

The score is the sum over all questions. With the example above, `{"no_livestock": true,
"meals_per_day": "two"}` scores 3 + 1 = **4**. Phrase boolean questions so that `true` means "poorer"; then a
higher score means a more eligible household. The configuration has no pass mark: the score is used to rank
and select households.

#### Validation rules

The admin rejects the document unless all of the following hold. The error names the exact place of the
problem, for example `questions[1].options[0].points: must be a whole number`.

- The top level is an object with only a `questions` key.
- `questions` is a list of **1 to 30** questions.
- Each question has exactly these keys, and no others:
  - `boolean`: `key`, `label`, `type`, `points`;
  - `choice`: `key`, `label`, `type`, `options`.
- `key` is lowercase letters, digits or `_`, starts with a letter, is at most 50 characters, and is
  **unique** within the programme.
- `label` is non-empty text of at most 200 characters.
- `type` is `boolean` or `choice`.
- `points` is a whole number from **0 to 100**. `true`/`false` and decimals are not accepted.
- A `choice` question has **2 to 20** options. Each option has exactly `value`, `label` and `points`;
  `value` follows the same rules as `key` and is unique within the question.

A household's answers must answer **every** question and **no others**: `true` or `false` for a `boolean`
question, and one of the option values for a `choice` question.

#### Changing questions

Once a programme has households, its eligibility questions **cannot be changed**. The households have already
been scored against them; changing the questions would make the stored answers and scores disagree with the
configuration. Get the questions right before registering households. See
[ADR 0008](adr/0008-cross-row-invariants-in-application-code.md).

### Human-readable codes

Households and participants get a code people can read out and write down, in the form
`<code prefix>-<year>-<6-digit number>`, for example `KEN-2026-000123`.

- The prefix is the programme's **code prefix**. Because prefixes are unique, every code is unique across
  the whole system.
- The year is the current year in the **programme's time zone**. Numbering restarts at `000001` each year.
- Households and participants are numbered separately, so a household and its participant usually have
  different numbers.
- Numbers are never reused. If a registration fails part-way, its number is skipped and leaves a gap. This
  is expected.
- A programme can issue at most 999,999 codes of each kind per year.
- Changing the code prefix later does not change codes already issued.

Codes are generated by `core.services.next_code`. See [ADR 0009](adr/0009-human-readable-codes.md).

### Graduation criteria

Graduation criteria are the rules a household must meet to graduate. Each programme has its own. Edit them
in the Django admin under **Graduation criteria**.

- Each criterion has a **metric** (one of seven, fixed in code), an **operator** (`gte`, `lte`, `eq` or
  `is_true`), a **value** for number metrics, and an **Active** box.
- Yes/no metrics use "is true" with no value. Number metrics use ≥, ≤ or = with a value. The database
  refuses any other combination.
- To retire a criterion, untick **Active**. Criteria cannot be deleted in the admin.
- A programme with no active criteria graduates nobody.

The full rules, who can graduate a household, and a hand-checked worked example are in
[GRADUATION.md](GRADUATION.md). See also [ADR 0012](adr/0012-graduation-engine-and-record.md).

The demo programmes' criteria are **synthetic values** from `DEMO_LIVELIHOODS` in `apps/core/demo_data.py`.
They are not the policy of any real programme.

### Kobo form mappings

Each KoboToolbox/ODK form that sends data needs one **form mapping** (Django admin → *Kobo/ODK
ingestion → Form mappings*). See [ADR 0014](adr/0014-kobo-ingestion.md) for the design.

| Field | Meaning |
|---|---|
| Programme | The programme the form feeds. |
| Form slug | Lower-case letters, digits and hyphens; unique. It becomes the webhook URL. |
| Creates | `Household enrolment`, `Mentor visit` or `Outcome survey`. |
| Field map | JSON object: **our field → the key in Kobo's submission JSON** (for example `"visited_on": "visit/date"`). Kobo uses `group/question` keys. |
| Active | Untick to refuse the form (404) without deleting it. |

**Our fields per form type** (★ = required):

- *Household enrolment:* ★`actor_email`, ★`area_code` (lowest-level area code), ★`household_size`,
  ★`cohort_name`, ★`first_name`, ★`last_name`, ★`sex`, ★`year_of_birth`, `national_id`, `phone_number`,
  ★`consent_version`, ★`consent_method` (`verbal_recorded`, `signed`, `thumbprint`),
  ★`consent_obtained_at` (ISO 8601; without an offset it is read in the programme's timezone), and
  ★`eligibility.<question key>` for **each of the programme's eligibility questions**. This is why the
  Kenya and Kaduna enrolment mappings differ.
- *Mentor visit:* ★`actor_email` (a Field Mentor covering the business), ★`business_code`,
  ★`visited_on`, ★`checklist.business_open`, ★`checklist.records_kept`,
  ★`checklist.stock_adequate`, ★`checklist.savings_this_week`, ★`checklist.separate_cash_box`, `notes`.
- *Outcome survey:* ★`household_code`, ★`round` (`baseline`, `midline`, `endline`), ★`conducted_on`,
  ★`monthly_income`, ★`monthly_savings`, ★`asset_value`, ★`food_secure`, `children_in_school` (empty
  means not applicable).

Values: dates as `YYYY-MM-DD`, numbers with a dot for decimals, yes/no answers as `yes`/`no`
(`true`/`false` and `1`/`0` also work). `actor_email` must be the email of an active member of the
programme; Kobo's `_submitted_by` works if enumerator accounts use staff emails.

Saving the mapping checks the field map: unknown fields and missing required fields are refused. Sample
payloads are in `tests/fixtures/kobo/`, and the field maps the tests use are in
`tests/integrations/kobo/conftest.py`.

#### Connecting the form in Kobo

1. Save the mapping. The admin shows the **ingest token once**; copy it. (Or run
   `python manage.py rotate_ingest_token --form <slug>`.)
2. In KoboToolbox: *Project → Settings → REST Services → Register a new service*. Endpoint
   `https://<your host>/api/v1/integrations/kobo/<form slug>/`, type JSON, and a custom HTTP header
   `X-Ingest-Token: <token>`. TODO(verify): exact menu names in the current KoboToolbox release.
3. Submit a test record and check *Raw submissions* in the admin.

To replace a leaked token, rotate it (admin action or the command); the old token stops working at once.

#### When submissions are rejected

*Raw submissions* lists every submission with its status and the fields that failed (values are never
shown). Fix the cause, for example add the missing area or correct the cohort name, then select the
submissions and run *Reprocess selected*, or run
`python manage.py reprocess_submissions --status rejected [--form <slug>]`. A duplicate (same Kobo UUID)
is answered 200 and ignored, so Kobo's retries never create a second record.
