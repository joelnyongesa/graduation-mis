# 0001. Modular monolith

## Status

Accepted — 2026-11-22

## Context

The system covers enrolment, livelihoods, monitoring, field-data ingestion, an API and an analytics export.
It will be handed over to a government ICT team with moderate Django skills. Traffic is modest: programme
staff, field mentors and a nightly export. The team running it may be small and may have limited
operational tooling.

## Decision

Build one Django project, deployed as one container image, split into Django apps with clear boundaries:
`core`, `participants`, `livelihoods`, `monitoring`, `integrations/kobo`, `integrations/export`, `api`,
`dashboard`.

Inside each app, views, serializers and commands call `services.py` (writes) and `selectors.py` (reads).
Apps talk to each other through those functions, not by writing to each other's models directly.

The same image runs the web service, migrations and the nightly export (as separate commands).

## Consequences

- One thing to build, test, deploy, monitor and roll back.
- Transactions across domains (for example, enrolment plus consent) are ordinary database transactions.
- Local development is `docker compose up`.
- Boundaries are enforced by convention and code review, not by the network. Without discipline, apps
  can become tangled.
- All parts scale together. A heavy export competes with the web service only if run in the same process;
  running it as a separate job avoids this.
- One bad deploy affects every feature. This is mitigated by CI and revision-based rollback.

## Alternatives considered

- **Microservices** (one service per domain). Rejected: more deployments, network failure modes,
  distributed transactions and monitoring, with no load that needs independent scaling. Too much for the
  receiving team to operate.
- **Single Django app with no internal boundaries.** Rejected: simpler at first, but harder to understand
  and change as the domain grows.
