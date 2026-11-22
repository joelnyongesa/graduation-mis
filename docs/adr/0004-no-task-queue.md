# 0004. No task queue

## Status

Accepted — 2026-11-22

## Context

The system has a few pieces of background-style work: the nightly lakehouse export, reprocessing rejected
Kobo submissions, and resetting demo data. A common Django pattern is Celery with Redis or another broker.
That adds at least two long-running components to deploy, secure, monitor and pay for, even when idle.
Expected volumes are small: field submissions arrive one at a time and the export runs once a day.

## Decision

Do not use a task queue or message broker.

- Periodic work is a Django **management command** (for example, `export_lakehouse`,
  `reprocess_submissions`). In production it runs as a **Cloud Run Job** triggered by **Cloud Scheduler**.
  On-premise it runs from `cron` (or a systemd timer) calling `docker compose run`.
- **Kobo submissions are processed synchronously** inside the HTTP request. The raw payload is stored first
  ([ADR 0006](0006-raw-submission-store-then-process.md)), so a failure never loses data and can be
  reprocessed by command.

## Consequences

- Fewer moving parts: one image, one database. Near-zero cost when idle.
- Jobs are ordinary commands that can be run by hand for support and testing.
- Long-running work inside a request is not possible. Each ingestion request must finish quickly; heavy
  processing would need a rethink.
- No automatic retries with back-off. Retries are manual (reprocess command) or rely on the sender
  retrying.
- Scheduling is configured outside the app (Cloud Scheduler or cron), so it must be documented in the
  deployment guide.

## Alternatives considered

- **Celery + Redis.** Rejected: extra infrastructure and operating knowledge for low volumes.
- **Database-backed queue (a jobs table polled by a worker).** Rejected for now: still needs an always-on
  worker process. Can be revisited by a new ADR if synchronous processing proves too slow.
