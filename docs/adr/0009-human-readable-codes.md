# 0009. Human-readable codes and the programme code prefix

## Status

Accepted — 2026-11-23

## Context

Users need short codes they can read out, write on paper and search for, in the form
`<COUNTRY>-<YEAR>-<6-digit sequence>`, for example `KEN-2026-000123` (SPEC.md §6). Two problems:

1. `Programme.country_code` is ISO 3166-1 alpha-2 (`KE`), but the code uses three letters (`KEN`).
2. Two programmes in the same country would both produce `KEN-2026-000001`, so codes would not identify a
   record without also knowing the programme.

Codes must also be unique when several people enrol households at the same time.

## Decision

- Add `Programme.code_prefix`: exactly three capital letters, **unique across programmes**. The demo
  programmes use `KEN` (Kenya) and `NGA` (Kaduna, Nigeria). A second Kenyan programme would pick another
  prefix. This makes every code unique across the whole system.
- Store the last number used in a `CodeSequence` row per programme, record type (household, participant;
  later business and savings group) and year. `core.services.next_code` locks that row with
  `SELECT … FOR UPDATE`, increments it and formats the code.
- The year is the current date in the programme's time zone. Numbering restarts at `000001` each year.
- When the six digits run out, `next_code` raises a validation error instead of producing a longer code.
- `CodeSequence` is not audit-logged: it is a counter, and every increment is implied by the audited record
  that received the code.

## Consequences

- Codes are unique system-wide, so a code alone finds a record, in the UI and in support calls.
- Concurrent enrolments in one programme queue briefly on the sequence row. At this system's scale (a few
  hundred enrolments a day) this is not noticeable.
- If the enclosing transaction rolls back, its number is not reused, leaving a gap. Codes are identifiers,
  not accounting numbers, so gaps are acceptable.
- A household and its participant get separate numbers from separate sequences, so their codes can differ.
- The prefix is configuration. Changing it after records exist does not change existing codes.

## Alternatives considered

- **Derive the prefix from the first part of `Programme.code`** (`KEN-GRAD` → `KEN`). No new field, but it
  depends on a naming convention that nothing enforces.
- **Map alpha-2 country codes to alpha-3.** Needs a country table or a dependency, and still collides for two
  programmes in one country.
- **`MAX(code) + 1`.** Two concurrent requests can read the same maximum and clash.
- **One Postgres `SEQUENCE` per programme, type and year.** Needs DDL at run time and does not restart per
  year cleanly.
