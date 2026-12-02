# Data contracts: lakehouse export

The nightly `export_lakehouse` command writes one Parquet file per entity
([SPEC.md §10.2](../../SPEC.md), [ADR 0017](../adr/0017-lakehouse-export-and-exit-flow.md)). Each
file below describes one entity: its columns, types, nullability and meaning. The code that defines
the same columns is `apps/integrations/export/contracts.py`. A test fails if the two disagree.

| Entity | Rows |
|---|---|
| [programmes](programmes.md) | Programmes and their configuration |
| [admin_areas](admin_areas.md) | Geography tree of each programme |
| [cohorts](cohorts.md) | Cohorts |
| [households](households.md) | Households |
| [participants](participants.md) | Participants, by pseudonymous key |
| [businesses](businesses.md) | Businesses |
| [business_owners](business_owners.md) | Which participants own which business |
| [disbursements](disbursements.md) | Seed-capital tranches |
| [savings_groups](savings_groups.md) | Business Savings Groups |
| [savings_group_memberships](savings_group_memberships.md) | Who belongs to which savings group |
| [savings_entries](savings_entries.md) | Savings, loans and repayments |
| [mentor_visits](mentor_visits.md) | Mentor visits and checklists |
| [outcome_surveys](outcome_surveys.md) | Baseline, midline and endline surveys |
| [graduation_records](graduation_records.md) | Graduated households |

## Rules shared by every entity

- **Location:** `<EXPORT_URI>/<entity>/dt=YYYY-MM-DD/part-000.parquet`. `EXPORT_URI` is
  `file:///…` locally and `gs://bucket/prefix` in production.
- **Incremental by default:** a file for day `D` holds the rows whose `updated_at` falls on `D`
  (00:00 to 24:00 UTC). With `--full`, it holds every row. Re-running a day replaces its files.
- **Every day has a file**, with no rows if nothing changed, so a missing file means a failed run.
- **Deletes are not exported.** Records are rarely deleted (foreign keys protect them); a consumer
  that needs to see deletions should take a `--full` snapshot.
- **Latest version wins:** the same `id` can appear on several days. Keep the row with the latest
  `updated_at`.
- **Parquet metadata** on every file: `entity`, `schema_version`, `export_mode` (`incremental` or
  `full`) and `exported_at` (UTC).
- **Every row has `programme_id`**, and money columns use the programme's `currency`.
- **Types:** UUIDs are strings; money is `decimal(14,2)`; timestamps are microseconds in UTC.

## What is never exported

Participant names, national IDs, phone numbers, participant UUIDs and codes, household, business and
savings-group codes (they share the participant code format), eligibility answers, mentor-visit
notes, business and savings-group names, and any reference to a user (mentor, recorder, the person
who obtained consent or triggered graduation). Consent records are not exported.

Participants appear only as `participant_key`: HMAC-SHA256 of the participant UUID keyed with
`EXPORT_PSEUDONYM_SECRET`. The key is the same across entities and days, so tables join; without the
secret it cannot be turned back into a participant. This is **pseudonymisation, not anonymisation**:
household, area, sex and year of birth together could still point to a person, so the exported data
is personal data and must be protected as such. TODO(verify): how the Kenya Data Protection Act,
2019 treats pseudonymised data.

## Changing a contract

1. Change `apps/integrations/export/contracts.py` and the entity's file here together.
2. Bump that entity's `schema_version` in both places.
3. Add an entry to `CHANGELOG.md`.
4. Never add a column that holds personal data without an ADR and an update to
   [DATA_PROTECTION.md](../DATA_PROTECTION.md).
