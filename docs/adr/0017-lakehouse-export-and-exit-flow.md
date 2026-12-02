# 0017. Lakehouse export, and what anonymisation reaches

## Status

Accepted — 2026-12-03

## Context

Phase 8 (SPEC.md §16) adds the lakehouse export (§10.2) and finishes the data-protection rules in
§8: no PII in logs, exports without identity fields, and exit with anonymisation. The plan was approved
at the start of the phase. SPEC.md fixes the outline: Parquet per entity, partitioned by day,
incremental by `updated_at`, a pseudonymous `participant_key`, data contracts per entity. It leaves
these open:

- which entities and columns are exported, and which fields count as "identity";
- how a run behaves on a day with no changes, on a re-run, and for deleted rows;
- what happens to mentor-visit notes, which are free text (open TODO in DATA_PROTECTION.md);
- what anonymisation does to raw Kobo payloads, and how long rejected payloads are kept (open TODO
  in ADR 0014);
- how the PII log filter decides what to redact;
- how an operator anonymises someone outside the household page.

## Decision

**Export** (`apps/integrations/export/`, command `export_lakehouse`)

- 14 entities: programmes, admin_areas, cohorts, households, participants, businesses,
  business_owners, disbursements, savings_groups, savings_group_memberships, savings_entries,
  mentor_visits, outcome_surveys, graduation_records. Each has a `programme_id` column and its own
  contract in `contracts.py` and `docs/data-contracts/`; a test keeps the two in step.
- **Only listed columns are read.** `values_list` takes the contract's source paths, so a new model
  field never reaches an export by accident.
- **Never exported:** participant names, national ID, phone, the participant's UUID and code,
  household, business and savings-group codes, eligibility answers, mentor-visit notes, business and
  savings-group names (they often contain a person's name), consent records, and every reference to
  a user. Staff are data subjects too, and analytics does not need to know who recorded what.
- **No household, business or savings-group codes.** All four record types take codes in one
  format (`KEN-2026-000123`) from separate counters (ADR 0009). A household is enrolled with its
  participant and the seed creates businesses in participant order, so the same string is often
  the code of a participant and of their household or business. Exporting those codes would export
  participant codes. Tables join on UUIDs instead. A test reproduces the collision. Found by
  exporting the seeded demo database and scanning the files, after the first version had shipped
  household and business codes.
- **`participant_key`** = HMAC-SHA256(participant UUID, `EXPORT_PSEUDONYM_SECRET`), 64 hex
  characters, in every entity that refers to a participant. The command refuses a secret shorter
  than 32 characters.
- **Files:** `<entity>/dt=YYYY-MM-DD/part-000.parquet`, overwritten on a re-run (idempotent). A day
  with no changes still gets a file with no rows, so a missing file means a failed run. Parquet
  metadata carries `entity`, `schema_version`, `export_mode` and `exported_at`.
- **Deletes are not exported.** Foreign keys protect most rows from deletion; consumers that need
  deletions take a `--full` snapshot.
- **Storage:** `file://` with the standard library; `gs://` with `google-cloud-storage`, imported
  only when used.

**Mentor-visit notes.** Notes are never exported. When a participant is anonymised, the notes of
every visit to a business they own are emptied, one save per visit so the change is audited. The
audit log now **masks `notes`** (as it already masked names and identity), because a copy kept
there would survive anonymisation.

**Kobo payloads** (Joel-owned module; tests committed first, then the implementation)

- `redact_submissions_for_participant` runs inside `anonymise_participant`. In processed
  submissions it redacts every personal value of the participant's enrolment, and the notes of
  visits to their businesses. It is idempotent.
- Received and rejected payloads are not linked to a participant, so they are covered by
  **retention**: `purge_rejected_submissions --days 90` (default 90) deletes rejected submissions
  received more than that long ago. It runs nightly in production (Phase 9).
- `participants.services` imports the Kobo service inside the function, because Kobo's processors
  import `participants.services` (a top-level import would be circular).

**PII log filter** (`apps/core/logging_filters.PiiRedactingFilter`, on the console handler). It
redacts by **key**: `first_name`, `last_name`, `full_name`, `national_id`, `phone_number`, `email`,
`notes`, in dict arguments, `extra=` attributes and `key=value` / `"key": "value"` text. It is a
safety net; the rule that services log codes and UUIDs only still applies.

**Entry points for anonymisation.** A management command (`anonymise_participant <code> --reason …
--by <email>`, which asks you to retype the code unless `--yes` is given) and a Participant admin action
with a confirmation page and a required checkbox. Both call the existing service as a named user, so
the audit trail names a person and the usual capability and scope checks apply. A superuser without
a membership is refused (ADR 0010 unchanged).

## Consequences

- Exported data is **pseudonymised, not anonymised**: household, area, sex and year of birth
  together can point to a person. Whoever receives the export must protect it as personal data.
  TODO(verify): how the Kenya Data Protection Act, 2019 treats pseudonymised data.
- Rotating `EXPORT_PSEUDONYM_SECRET` changes every key; downstream joins across the change break.
- One export reads each entity whole into memory. That is fine for demo volumes (hundreds of
  households); a large programme would need batching per file.
- The entity files of one run are read in separate statements, so a write during the run can make
  them slightly inconsistent with each other. The next day's run picks up the change.
- Audit entries for visit notes written **before** this change still hold the old text. The demo
  data is synthetic, so no clean-up migration is written; a real deployment would need one.
- The log filter cannot catch a name typed into a message without its key, and does not rewrite
  exception tracebacks.
- Re-sending a purged rejected submission is accepted as new, because its UUID is gone. That is
  intended: the original was never processed.

## Alternatives considered

- **Hash with plain SHA-256** instead of HMAC: anyone with a list of participant UUIDs could
  recompute the keys. Rejected.
- **Export every model column and drop known PII**: a new field would leak by default. Rejected
  in favour of an allow-list.
- **Keep notes but scan them for names**: unreliable, and needs a list of every participant's name.
  Rejected.
- **Redact rejected payloads instead of deleting them**: a rejected payload may hold personal data
  under keys the mapping does not know. Deleting after a fixed time is simpler and certain.
- **pyarrow-stubs for typing**: a new dependency for type hints only; pyarrow is typed `Any` instead.
