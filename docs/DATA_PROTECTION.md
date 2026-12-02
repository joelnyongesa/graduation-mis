# Data protection

This document maps the data-protection rules in SPEC.md §8 to the features that implement them. It describes the system as it stands in **Phase 8** and marks what is planned for later phases.

The system is designed to follow the principles of the Kenya Data Protection Act, 2019: consent, data
minimisation, role-limited access, an audit trail, and anonymisation on exit.
TODO(verify): check each principle below against the text of the Act and cite the relevant provisions. No
section numbers are given here on purpose, because they have not been checked.

This is a portfolio project. It is not legal advice, and it has not been assessed for compliance with any
law.

## Principles and features

| Rule (SPEC.md §8) | Principle served | What exists (Phase 4) | Planned |
|---|---|---|---|
| 1. Synthetic data only | Lawful processing; no real people's data in a demo | `seed_demo` generates fictional people with Faker. Only top-level region names are real places. Test factories use `example.org` emails. | — |
| 2. Minimisation | Data minimisation (TODO(verify)) | Models hold only the fields listed in SPEC.md §6. Identity data (national ID, phone) is kept in a separate `ParticipantIdentity` table. Adding a personal-data field requires an ADR and an update to this document. Phase 4 adds no personal-data fields (see [Livelihoods, surveys and graduation](#livelihoods-surveys-and-graduation)). | — |
| 3. No PII in logs | Confidentiality, security of processing (TODO(verify)) | Services log codes and UUIDs only, never names, national IDs or phone numbers; tests check the enrolment log and the graduation log. As a safety net, `apps.core.logging_filters.PiiRedactingFilter` on the log handler redacts the values of known personal-data keys (`first_name`, `last_name`, `full_name`, `national_id`, `phone_number`, `email`, `notes`) in log arguments, `extra=` fields and `key=value` text (ADR 0017). It matches keys, so a name written into a message on its own is not caught. | — |
| 4. No PII in URLs | Confidentiality | Admin, API and dashboard URLs use UUIDs and programme codes; filters take UUIDs, codes and dates only. | — |
| 5. Exports exclude identity fields | Pseudonymisation, minimisation (TODO(verify)) | `export_lakehouse` exports an allow-list of columns per entity ([data contracts](data-contracts/README.md)). Participants appear only as `participant_key`, HMAC-SHA256 of their UUID with `EXPORT_PSEUDONYM_SECRET`. Names, national IDs, phone numbers, participant UUIDs and codes, household, business and savings-group codes, eligibility answers, visit notes, business and group names, consent records and user references are never exported; tests check both the column names and the file contents. The export is pseudonymised, not anonymised: whoever receives it must protect it as personal data (ADR 0017). | — |
| 6. Audit | Accountability (TODO(verify)) | `django-auditlog` records every change to every model, with the signed-in user as actor. `User` entries leave out the password hash. Participant names, national IDs and phone numbers appear only as `[redacted]`, so the log never holds a copy that anonymisation would miss. The `CodeSequence` counter is not audited (ADR 0009). Revealing a full national ID or phone number is logged as an explicit `access` entry naming the user, the participant and the field, never the value (see [Identity data and access](#identity-data-and-access)). | — |
| 7. Exit and anonymisation | Storage limitation; right to erasure (TODO(verify)) | `Participant` has `exit_reason` and `anonymised_at`. Database constraints: an exited participant must have an exit reason, and only an exited participant can be anonymised. Deleting a `ParticipantIdentity` never deletes the participant's programme data. `participants.services.anonymise_participant` replaces names with ANONYMISED, deletes the identity record and sets `anonymised_at`; the household page offers it behind a confirmation step (ADR 0016), as do the `anonymise_participant` management command and a Participant admin action (ADR 0017). Anonymisation also empties the notes of visits to the participant's businesses and redacts the processed Kobo payloads that held their data. | — |
| 8. Consent withdrawal | Consent can be withdrawn (TODO(verify)) | `ConsentRecord.withdrawn_at`, which cannot be earlier than `obtained_at`. `withdraw_consent` records the withdrawal, exits the participant, then anonymises them; offered on the household page with a confirmation step. | — |
| 9. Secrets | Security of processing | Secrets come only from environment variables (Secret Manager in production). `.env` is git-ignored; `.env.example` holds dummy values. A pre-commit hook blocks obvious secrets. | — |
| 10. This document | Accountability | This mapping. | Updated in every phase that touches personal data. |
| Role-limited access (SPEC.md §7) | Confidentiality; access limited to what each role needs (TODO(verify)) | Deny by default: a capability matrix per role, area-subtree scoping for Field Mentors, masking, audited reveal, and small-number suppression for Government Viewers. Superusers get no access to programme data without a membership. See [Role-limited access](#role-limited-access). The read-only API (ADR 0013) admits only Programme Admins, M&E Officers and programme-bound API keys, never returns participant names, national IDs, phone numbers, eligibility answers or mentor-visit notes, and has an endpoint test for each ❌ that applies to it. The dashboard (ADR 0015) checks one capability per view, with a view test for each ❌ that has a page. | — |

## Consent

- A `Participant` cannot be created without consent. `participants.services.enrol_participant` takes the
  consent details as a required argument and creates the `Participant`, its `ConsentRecord` and its optional
  `ParticipantIdentity` in one transaction. If anything fails, nothing is saved.
- The consent must have been obtained by a user who is a member of the programme, and cannot be dated in the
  future.
- Each consent records its version, when and how it was obtained (`verbal_recorded`, `signed` or
  `thumbprint`), and who obtained it.
- A participant has **at most one active** (not withdrawn) `ConsentRecord`. This is a database constraint.
- The Django admin cannot add participants; enrolment goes through the service only.

TODO(verify): which consent methods and what consent content are acceptable under the Act.

## Identity data and access

- National ID and phone number live only in `ParticipantIdentity`, one row per participant, so they can be
  restricted, left out of exports and deleted cleanly.
- `ParticipantIdentity` is **not shown in the Django admin** at all.
- **Masking.** Programme Admins and M&E Officers see national ID and phone masked: only the last three
  characters are shown (`•••••123`). A value of three characters or fewer is hidden completely (`•••`), so a
  short value is never shown in full. Field Mentors and Government Viewers get no identity data, masked or
  not (`apps/core/masking.py`, `participants.selectors.masked_identity_for_user`).
- **Reveal with audit.** Seeing one full value is a separate action, `participants.services.reveal_identity`.
  It requires the `REVEAL_IDENTITY` capability (Programme Admin, M&E Officer) and the participant to be in
  the user's scope; otherwise it is refused and nothing is logged. Before the value is returned, it writes a
  `django-auditlog` entry with action `access`, naming the user, the participant and the field
  (`national_id` or `phone_number`). The entry **never holds the value**. The field to reveal is looked up
  in a fixed list in code, never taken from the request as an attribute name.
- As of Phase 4 there is no screen with a "reveal" button yet. It arrives with the views in Phases 5 and 7.

## Role-limited access

What each role may see and do is set out in SPEC.md §7 and
[ADR 0010](adr/0010-role-based-permissions.md). The rules that protect personal data are:

- **Deny by default.** A user gets nothing in a programme unless they are active, the programme is active,
  and they have a `ProgrammeMembership` there. Every check goes through `apps/core/permissions.py`.
- **Superusers get no app access.** Superusers administer the system in the Django admin. Without a
  membership, a superuser is denied programme data like any other user. Giving a superuser a membership is
  a normal admin change, and is audit-logged.
- **Field Mentors see their own areas only.** Selectors return only records whose area is one of the
  mentor's assigned areas or lies below one. Records outside that scope are not returned at all.
- **Government Viewers see aggregates only.** They get no record-level data and no names.

### Small-number suppression

Every aggregate shown to a Government Viewer goes through `apps/core/suppression.py`
([ADR 0011](adr/0011-small-number-suppression.md)). The threshold is 5, fixed in code; changing it needs an
ADR.

- **Primary suppression.** A count from 1 to 4 is hidden (shown as "<5"). A count of 0 is shown, because it
  identifies nobody. A count of exactly 5 is shown. The total is hidden by the same rule.
- **Secondary suppression.** If the total is shown and exactly one group is hidden, the hidden number could
  be worked out as "total minus the others". So the smallest non-zero group still shown is hidden too.
- Other roles see exact counts within their own scope.
- **Known remaining risk: differencing across queries.** Suppression protects one table at a time. Someone
  who can run two differently filtered queries could subtract the results to recover a small number. This
  is handled in Phase 7 by giving Government Viewers no filters at all: they see fixed tables only (ADR 0015).
  If filters are ever added for them, this must be revisited.
- On the overview, a cohort's graduate count is hidden when either the graduates or the non-graduates
  number 1–4, and the rate is shown only when both are visible. Money totals are hidden when the whole
  scope has fewer than 5 participants (ADR 0015).

TODO(verify): whether this level of suppression is sufficient under the Act and any official guidance on
it.

### Interfaces in Phase 7

The API (ADR 0013) and the dashboard (ADR 0015) both use the permission layer, and each ❌ in §7 that has a
view or endpoint has a test there. The dashboard shows identity data only masked, reveals one value at a
time by POST with an audit entry and `Cache-Control: no-store`, and its CSV of households carries codes
only. API keys are stored only as hashes,
shown once on creation, and their creation and revocation are audit-logged.

## Livelihoods, surveys and graduation

Phase 4 adds businesses, disbursements, savings groups, mentor visits, outcome surveys and graduation. It
adds **no new personal-data fields**.

- **Businesses and savings groups** refer to participants by link only (owners, members). Names stay in
  `Participant`. Field Mentors see a business only when an owner's household is in their areas
  ([ADR 0012](adr/0012-graduation-engine-and-record.md)).
- **Outcome surveys** hold household-level figures: monthly income, monthly savings, asset value, food
  security and whether children are in school. They name no person.
- **Graduation records** hold the household reference, the user who triggered the graduation, the time and
  a snapshot of the criteria results. They hold no personal data beyond the household reference.
- **Mentor-visit notes** are free text, so they could hold anything a mentor types. Guidance: **mentors
  should not write names, national ID numbers or phone numbers in visit notes**; refer to the business code
  instead. The system does not enforce this. To limit the harm when it happens (ADR 0017): notes are never
  exported; anonymising a participant empties the notes of every visit to a business they own; and the
  audit log records that notes changed but never their text. Audit entries written before Phase 8 still
  hold old note text (synthetic demo data only; a real deployment would need a clean-up).
- All new models are audit-logged. Services log codes and UUIDs only.

## Kobo/ODK ingestion (Phase 6)

See [ADR 0014](adr/0014-kobo-ingestion.md).

- **Raw payloads hold personal data.** Enrolment submissions carry names, national ID and phone. Once an
  enrolment is processed, those values in the stored `RawSubmission.payload` are replaced with
  `[redacted]`; the data then lives only in `Participant` and `ParticipantIdentity`, under the normal
  access rules. Rejected payloads keep the values until they are fixed and reprocessed.
- **Support screens never show payload values,** only the keys, the status and the error per field.
  Error messages never repeat the submitted value.
- **Logs** carry the submission id, form slug, status and the names of failing fields only.
- **Ingest tokens** are stored as SHA-256 hashes, shown once, and rotated with one command.
- **Consent** is required as for any enrolment: the form must supply version, method, time and the
  member who obtained it, and `enrol_participant` refuses the submission otherwise.
- **On anonymisation** (ADR 0017), the processed enrolment payload that created the participant has every
  personal value redacted, and processed mentor-visit payloads for their businesses have the notes
  redacted.
- **Retention:** rejected submissions are deleted 90 days after they were received
  (`purge_rejected_submissions --days 90`, nightly in production from Phase 9). Received and processed
  submissions are not purged. TODO(verify): whether 90 days is a defensible retention period.

## Demo accounts

With `DEMO_MODE=True`, `seed_demo` creates one account per role on `example.org` with the password from
`DEMO_USER_PASSWORD`. All demo data is synthetic. Never enable demo mode on a deployment that holds real
data. See [ADR 0007](adr/0007-demo-mode.md).
