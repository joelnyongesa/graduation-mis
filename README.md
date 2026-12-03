# Graduation MIS

A Management Information System (MIS) for poverty-graduation programmes. A graduation programme moves
extremely poor households out of poverty through a sequenced package: targeting and enrolment, seed capital
paid in tranches, business training, mentoring visits and Business Savings Groups (BSGs). This system records
that work and measures progress through baseline, midline and endline surveys against configurable graduation
criteria. One codebase serves two demo programmes ("Kenya" and "Kaduna, Nigeria") that differ only through
configuration.

> **Disclaimer.** This is an independent portfolio project. It is not affiliated with, endorsed by or branded
> as any real organisation. It uses **synthetic (fake) data only**. Do not load real personal data into it.

**Status:** v0.10.3 — Phases 1–8 done and deployed to Google Cloud Run (Phase 9). Programmes, geography,
participants and consent, permissions, livelihoods, monitoring with the graduation engine, a read-only REST
API, Kobo/ODK ingestion, a web dashboard that follows the wireframes (desktop, phone, dark), and a
pseudonymised lakehouse export. See [docs/HANDOVER.md](docs/HANDOVER.md) and [CHANGELOG.md](CHANGELOG.md).

## Live demo

**<https://graduation-mis-576044842106.europe-west1.run.app>**. All data is synthetic.

On the sign-in page, choose one of the demo buttons. Each one signs you in as a different role:

| Account | Role | What you can see |
|---|---|---|
| `admin.demo@example.org` | Programme Admin | Everything, including programme configuration and team members |
| `me.demo@example.org` | M&E Officer | Participants, identity reveal (audited), disbursements, graduation, CSV export, API |
| `mentor.demo@example.org` | Field Mentor | Participants and mentor visits in their own areas only |
| `viewer.demo@example.org` | Government Viewer | Aggregates only, with small numbers suppressed |

The demo password is not written here because the sign-in page fills it in. The first request after a
quiet period can take a few seconds, because the service scales to zero.

---

## Quick start (about 5 minutes)

### What you need on your machine

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose).
- [uv](https://docs.astral.sh/uv/) (Python package manager; it installs Python 3.12 for you).
- Optional: GNU Make. Every `make` command below has a raw-command alternative.
  - Windows: `winget install ezwinports.make`. If that ID is not found, run `winget search make`.
    `choco install make` or `scoop install make` also work. WSL is not needed.
  - macOS and Linux usually have `make` already.

### Steps

1. Create your local environment file from the template.

   ```sh
   cp .env.example .env        # macOS / Linux / Git Bash
   copy .env.example .env      # Windows cmd / PowerShell
   ```

2. Start PostgreSQL and the app. Migrations run automatically when the app starts.

   ```sh
   make up
   # or: docker compose up -d --build
   ```

3. Create an admin account.

   ```sh
   make superuser
   # or: docker compose exec app python manage.py createsuperuser
   ```

. Load the synthetic demo data (two programmes, Kenya and Kaduna, ~300 households each, one demo
   account per role on `example.org`). Safe to run again.

   ```sh
   make seed
   # or: docker compose exec app python manage.py seed_demo
   # start again from scratch (needs DEMO_MODE or DEBUG): make seed ARGS=--reset
   ```

   The demo accounts can sign in only when `.env` sets `DEMO_MODE=True` and a strong
   `DEMO_USER_PASSWORD` before seeding (see [ADR 0007](docs/adr/0007-demo-mode.md)).

5. Open in your browser:
   - Admin: <http://localhost:8000/admin/>
   - Health check: <http://localhost:8000/healthz> — should return
     `{"status": "ok", "db": "ok", "version": "dev"}`.

To stop everything: `make down` (or `docker compose down`). To follow logs: `make logs`
(or `docker compose logs -f`).

**Port clash?** Compose publishes Postgres on host port `5433` by default, because `5432` is often taken by a
local Postgres install. Change `POSTGRES_HOST_PORT` in `.env` if `5433` is also taken.

---

## Running the checks

Checks run on your host machine (not in the container) against the Compose Postgres.

```sh
uv sync          # install dependencies into .venv
make db          # start only Postgres (or: docker compose up -d db)
make check       # lockfile check + lint + type-check + migrations check + tests
```

Raw equivalents of `make check`:

```sh
uv lock --check
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run python manage.py makemigrations --check --dry-run --settings=config.settings.test
uv run pytest
```

Install the git pre-commit hooks (ruff and secret detection) once per clone:

```sh
uv run pre-commit install
```

**Can't run Python on your machine?** Some managed laptops block locally installed Python
(for example through Windows Application Control). Run the same checks inside a Linux container
instead. Only Docker is needed:

```sh
make check-docker
# or, without make:
docker compose --profile tools run --rm --build tools make check
```

Run `make help` to list every target. Targets: `help`, `up`, `down`, `logs`, `db`, `migrate`,
`superuser`, `seed`, `shell`, `test`, `cov`, `lint`, `fmt`, `type`, `migrations-check`,
`lock-check`, `check`, `check-docker`. `export` arrives in Phase 8.

---

## Repository layout

```
graduation-mis/
├── config/              # settings (base, local, test, production), urls, wsgi, asgi
├── apps/
│   ├── core/            # programmes, areas, users, roles, permissions, health check
│   ├── participants/    # households, participants, identity, consent, cohorts
│   ├── livelihoods/     # businesses, disbursements, savings groups
│   ├── monitoring/      # mentor visits, surveys, graduation criteria and engine
│   ├── integrations/kobo/ # Kobo/ODK webhook, raw submissions, form mappings
│   ├── api/             # read-only REST API v1, API keys
│   └── dashboard/       # server-rendered pages following the wireframes (HTMX, app.css)
├── templates/
├── static/vendor/       # vendored front-end assets (no CDNs)
├── docs/                # architecture, configuration, ADRs (more in later phases)
├── tests/               # mirrors apps/
├── .github/workflows/   # CI
├── Dockerfile
├── docker-compose.yml
├── Makefile
├── pyproject.toml / uv.lock
└── .env.example
```

The lakehouse export (`integrations/export`) arrives in Phase 8. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## API

A read-only REST API lives at `/api/v1/` (ADR 0013). Machine clients use a key bound to one programme:

```sh
docker compose exec app python manage.py create_api_key --programme KEN-GRAD --name "my client"
curl -H "Authorization: Api-Key <key>" http://localhost:8000/api/v1/households/
```

Signed-in Programme Admins and M&E Officers can browse it with `?programme=KEN-GRAD`. The OpenAPI schema is
at `/api/v1/schema/` and Swagger UI at `/api/v1/docs/`. Participant names and identity fields are never
returned.

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — system context, app boundaries, request and data flows.
- [docs/CONFIGURATION.md](docs/CONFIGURATION.md) — settings modules, every environment variable, and
  how to configure a new programme.
- [docs/DATA_PROTECTION.md](docs/DATA_PROTECTION.md) — data-protection rules mapped to features.
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) — production install: Docker Compose on one VM (tested), or
  Google Cloud Run (written, not yet tested against a real project).
- [docs/RUNBOOK.md](docs/RUNBOOK.md) — incidents, escalation, rollback, database restore, support tasks.
- [docs/adr/](docs/adr/README.md) — Architecture Decision Records.
- [docs/HANDOVER.md](docs/HANDOVER.md) — where the build stands, what Phase 9 still owes, and how to
  work on the development machine.
- [CHANGELOG.md](CHANGELOG.md) — release history.

---

## Screenshots

Sign in at http://localhost:8000/ (with `DEMO_MODE=True`, use the demo buttons). Screenshots are added
with the demo deployment in Phase 9.

## Demo

Demo logins per role (Programme Admin, M&E Officer, Field Mentor, Government Viewer) will be listed here in
Phase 9. See [ADR 0007](docs/adr/0007-demo-mode.md) for how demo mode works.
