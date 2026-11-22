# 0005. Serverless Postgres

## Status

Accepted — 2026-11-22

## Context

The hosted demo needs PostgreSQL 16 (the app uses `ArrayField` and database constraints, and tests run on
Postgres). The demo is used occasionally, so it is idle most of the time. A managed database that runs
continuously (such as a Cloud SQL instance) is billed while idle. The web service on Cloud Run already
scales to zero; the database should not be the main cost.

## Decision

Use a serverless Postgres provider (Neon, free tier) for the hosted demo, connected through
`DATABASE_URL`. Do not use Cloud SQL.

The application only depends on standard PostgreSQL through `DATABASE_URL`. It uses no provider-specific
features, so the database can be moved to Cloud SQL, another managed Postgres, or the on-premise Compose
Postgres by changing that variable and restoring a dump.

## Consequences

- Idle cost is near zero for the demo.
- Standard Postgres: `pg_dump` / `pg_restore` work for backup and migration.
- **Cold starts:** after a period of inactivity the database suspends, and the first request waits while it
  resumes. Combined with a Cloud Run cold start, the first page load can be slow. Health checks may time out
  during this window. TODO(verify): measure the actual resume time and set probe timeouts accordingly.
- **Free-tier limits** on storage, compute hours and connections apply and can change.
  TODO(verify): check the provider's current free-tier limits before relying on them.
- A third-party provider outside Google Cloud adds a dependency and a network hop. Credentials are held in
  Secret Manager.
- A real government deployment would likely choose a different database host (on-premise or a paid
  managed service) based on data-residency and support requirements. TODO(verify): data-residency
  requirements for a real deployment.

## Alternatives considered

- **Cloud SQL for PostgreSQL.** Rejected for the demo: billed while idle. A reasonable choice for a real
  production deployment with steady use.
- **Postgres in a container on a VM.** Rejected for the hosted demo: an always-on VM to run and patch. This
  is the documented on-premise path instead.
- **SQLite.** Rejected: does not support `ArrayField` or behave like Postgres for constraints.
