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
| `API_THROTTLE_RATE` | No | `120/min` | API | Phase 5 (not used yet) | Per-API-key rate limit. |
| `EXPORT_URI` | Yes (when exporting) | — | Lakehouse export | Phase 8 (not used yet) | Where Parquet files are written: `file:///app/exports` or `gs://bucket/prefix`. |
| `EXPORT_PSEUDONYM_SECRET` | Yes (when exporting) | — | Lakehouse export | Phase 8 (not used yet) | HMAC secret for pseudonymous `participant_key`. Keep it stable; changing it changes every key. |
| `SENTRY_DSN` | No | Empty (disabled) | Error monitoring | Phase 9 (not used yet) | Optional error-reporting endpoint. |
| `DEMO_MODE` | No | `False` | `seed_demo`, login page | Phase 2 (`seed_demo`); login page Phase 7 | When `True`, `seed_demo` gives the demo accounts (one per role) a usable password; when `False` they are created without one and cannot sign in. From Phase 7 the login page also shows demo buttons. See [ADR 0007](adr/0007-demo-mode.md). Never enable on a real deployment. |
| `DEMO_USER_PASSWORD` | Yes (when `DEMO_MODE=True`) | — | `seed_demo` | Phase 2 | Password given to the demo accounts. Must pass Django's password validators, or `seed_demo` stops with an error. |

### Production-only behaviour (not configurable by variables)

`config.settings.production` always enables:

- `SECURE_SSL_REDIRECT` (HTTP → HTTPS), except `/healthz`, so platform probes work.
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

Programme configuration is covered from Phase 2. Programmes are configured in the Django admin, not in
code. See [ADR 0003](adr/0003-programme-configuration-model.md).

### Admin levels

Planned (Phase 2).

### Eligibility questions

Planned (Phase 2).

### Graduation criteria

Planned (Phase 4).

### Kobo form mappings

Planned (Phase 6).
