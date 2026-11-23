# 0008. Cross-row invariants are enforced in application code

## Status

Accepted — 2026-11-23

## Context

SPEC.md §6 asks for a database constraint for every invariant, because validation in code alone can be
bypassed. Postgres `CHECK` constraints only see one row, and Django 5.2 has no composite foreign keys. Several
Phase 2 rules involve other rows or tables:

- an `AdminArea` is one level below its parent, in the same programme, and no deeper than the programme's
  `admin_level_names`;
- a programme cannot drop a level that already has areas;
- a `Household`'s area is in the same programme and at the lowest level;
- a `Participant`'s household and cohort belong to the same programme;
- a `ProgrammeMembership`'s areas belong to its programme, and a Field Mentor has at least one area;
- a programme's eligibility questions cannot change once households have been scored with them.

The only way to enforce these inside Postgres is triggers written in PL/pgSQL.

## Decision

- **Single-row rules are database constraints** (`UniqueConstraint`, `CheckConstraint`), each with a test.
- **Cross-row rules are enforced in application code**: in the model's `clean()` (which the Django admin
  runs on every save) and in the service that creates or changes the record. Each rule has a test.
- All writes go through services or the admin. Views, API viewsets, Kobo processors and management commands
  never create these records with a bare `Model.objects.create()`.
- No triggers.

## Consequences

- Error messages are clear and translated, and appear next to the right field in forms.
- The rules live in Python a Django developer can read, test and change; there is no SQL to maintain
  alongside the migrations.
- A write that skips `clean()` and the services (for example a raw `QuerySet.update()`, `bulk_create()`, or
  SQL run directly against the database) can store data that breaks these rules. Code review must reject such
  writes for these models.
- Known gap: a national ID is not unique within a programme at database level (the identity row reaches the
  programme only through two joins). Duplicate detection belongs to ingestion (Phase 6).

## Alternatives considered

- **Postgres triggers for each rule.** Strongest guarantee, but around six hand-written PL/pgSQL functions
  that a team with moderate Django skills would have to maintain, debug and keep in step with migrations.
- **Denormalising `programme` onto every child table with composite checks.** Not possible without composite
  foreign keys, and it duplicates data that can then disagree.
