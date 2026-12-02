# Architecture Decision Records

An Architecture Decision Record (ADR) captures one significant decision: what was decided, why, and what it
costs. ADRs help a new team understand why the system looks the way it does before they change it.

## Rules

- One decision per file, named `NNNN-short-title.md` (four-digit number, never reused).
- Write an ADR when a decision is hard to reverse, affects several apps, or deviates from `SPEC.md`.
- Do not edit an accepted ADR to change the decision. Write a new ADR that supersedes it, and set the old
  one's status to "Superseded by NNNN".
- Keep each ADR to about one page.

## Format

Each ADR has these sections, in this order:

1. **Title** — `# NNNN. Short decision title`
2. **Status** — Proposed, Accepted, Deprecated, or Superseded by NNNN; plus the date.
3. **Context** — the problem and the forces at play.
4. **Decision** — what we will do.
5. **Consequences** — what becomes easier and what becomes harder. Include the downsides.
6. **Alternatives considered** — what else was considered and why it was rejected.

## Index

| No. | Title | Status |
|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith | Accepted |
| [0002](0002-server-rendered-htmx.md) | Server-rendered templates with HTMX | Accepted |
| [0003](0003-programme-configuration-model.md) | Programme configuration model | Accepted |
| [0004](0004-no-task-queue.md) | No task queue | Accepted |
| [0005](0005-serverless-postgres.md) | Serverless Postgres | Accepted |
| [0006](0006-raw-submission-store-then-process.md) | Store raw submissions, then process | Accepted |
| [0007](0007-demo-mode.md) | Demo mode with real per-role logins | Accepted |
| [0008](0008-cross-row-invariants-in-application-code.md) | Cross-row invariants in application code | Accepted |
| [0009](0009-human-readable-codes.md) | Human-readable codes and the programme code prefix | Accepted |
| [0010](0010-role-based-permissions.md) | Role-based permissions: capability matrix and scoping | Accepted |
| [0011](0011-small-number-suppression.md) | Small-number suppression for Government Viewers | Accepted |
| [0012](0012-graduation-engine-and-record.md) | Graduation engine and graduation record | Accepted |
| [0013](0013-api-v1.md) | API v1: read-only, one programme per request, no names | Accepted |
| [0014](0014-kobo-ingestion.md) | Kobo/ODK ingestion: store first, process once, explain every rejection | Accepted |
| [0015](0015-dashboard.md) | Dashboard: server-rendered pages, one capability per view | Accepted |
| [0016](0016-dashboard-follows-the-wireframes.md) | The dashboard follows the wireframes canvas | Accepted |
| [0017](0017-lakehouse-export-and-exit-flow.md) | Lakehouse export, and what anonymisation reaches | Accepted |
| [0018](0018-deployment-paths.md) | Deployment paths: Compose on a VM, and Cloud Run by tag | Accepted |
