# 0003. Programme configuration model

## Status

Accepted — 2026-11-22

## Context

The same system must serve graduation programmes in different countries. The two demo programmes,
"Kenya" and "Kaduna, Nigeria", have different geography (County / Sub-county / Ward / Village versus
State / LGA / Ward / Community), currencies, time zones, eligibility questions and graduation thresholds.
Forking the code per country, or adding `if country == …` branches, would multiply maintenance and testing.

## Decision

Separate three layers:

1. **Core** — the same everywhere, in code: the data model, the enrolment and consent rules, the
   graduation engine, permissions, ingestion and export.
2. **Configurable** — per `Programme` record, edited in the Django admin and validated on save:
   - `admin_level_names` — the names of each geography level.
   - `currency` (ISO 4217) and `timezone` (IANA).
   - `eligibility_questions` — JSON validated against a schema in `apps/core/schemas.py`.
   - `GraduationCriterion` rows — a metric from a fixed whitelist, an operator (`gte`, `lte`, `eq`,
     `is_true`) and a value.
   - Kobo `FormMapping` rows — form slug to target entity and field mapping.
3. **Country-specific code** — avoided. If a real need appears that configuration cannot express, it must
   be justified in a new ADR.

Kenya and Kaduna differ only by configuration. Tests are parametrised to run against both.

## Consequences

- A new programme is set up in the admin, not by a developer change.
- One test suite covers all programmes.
- Graduation rules are data, but cannot run arbitrary code: metrics map to explicit functions; no `eval`.
- The configuration surface must be validated carefully. Bad JSON or inconsistent levels would otherwise
  break data entry. Validation happens on save, with database constraints where possible.
- Anything outside the whitelist (a new metric, a new kind of question) still needs a code change and a
  release.
- Changing configuration after data exists (for example, renaming levels or changing criteria) can affect
  historical reports. This needs care and is audit-logged.

## Alternatives considered

- **Fork or branch per country.** Rejected: fixes must be applied many times; versions drift.
- **Country plug-in modules in code.** Rejected for now: more flexible, but each country becomes a code
  deliverable and the receiving team must maintain it.
- **Fully dynamic forms and rule expressions.** Rejected: hard to validate and test, and a security risk
  if expressions are evaluated.
