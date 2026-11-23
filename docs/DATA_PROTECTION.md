# Data protection

This document maps the data-protection rules in SPEC.md §8 to the features that implement them. It
describes the system as it stands in **Phase 2** and marks what is planned for later phases.

The system is designed to follow the principles of the Kenya Data Protection Act, 2019: consent, data
minimisation, role-limited access, an audit trail, and anonymisation on exit.
TODO(verify): check each principle below against the text of the Act and cite the relevant provisions. No
section numbers are given here on purpose, because they have not been checked.

This is a portfolio project. It is not legal advice, and it has not been assessed for compliance with any
law.

## Principles and features

| Rule (SPEC.md §8) | Principle served | What exists (Phase 2) | Planned |
|---|---|---|---|
| 1. Synthetic data only | Lawful processing; no real people's data in a demo | `seed_demo` generates fictional people with Faker. Only top-level region names are real places. Test factories use `example.org` emails. | — |
| 2. Minimisation | Data minimisation (TODO(verify)) | Models hold only the fields listed in SPEC.md §6. Identity data (national ID, phone) is kept in a separate `ParticipantIdentity` table. Adding a personal-data field requires an ADR and an update to this document. | — |
| 3. No PII in logs | Confidentiality, security of processing (TODO(verify)) | Services log codes and UUIDs only, never names, national IDs or phone numbers; a test checks the enrolment log. | Phase 8: a logging filter that redacts known PII keys, with a test. |
| 4. No PII in URLs | Confidentiality | Admin URLs use UUIDs. | Phase 5 and 7: API and dashboard URLs use UUIDs or codes only. |
| 5. Exports exclude identity fields | Pseudonymisation, minimisation (TODO(verify)) | — | Phase 8: the lakehouse export uses a pseudonymous `participant_key` (HMAC-SHA256) and never exports names, national IDs or phone numbers. |
| 6. Audit | Accountability (TODO(verify)) | `django-auditlog` records every change to every model, with the signed-in user as actor. `User` entries leave out the password hash. Participant names, national IDs and phone numbers appear only as `[redacted]`, so the log never holds a copy that anonymisation would miss. The `CodeSequence` counter is not audited (ADR 0009). | Phase 3: "reveal national ID" logged as an explicit event. |
| 7. Exit and anonymisation | Storage limitation; right to erasure (TODO(verify)) | `Participant` has `exit_reason` and `anonymised_at`. Database constraints: an exited participant must have an exit reason, and only an exited participant can be anonymised. Deleting a `ParticipantIdentity` never deletes the participant's programme data. | Phase 8: `anonymise_participant` service, management command and admin action. |
| 8. Consent withdrawal | Consent can be withdrawn (TODO(verify)) | `ConsentRecord.withdrawn_at`, which cannot be earlier than `obtained_at`. | Phase 8: withdrawal triggers the exit flow, then anonymisation. |
| 9. Secrets | Security of processing | Secrets come only from environment variables (Secret Manager in production). `.env` is git-ignored; `.env.example` holds dummy values. A pre-commit hook blocks obvious secrets. | — |
| 10. This document | Accountability | This mapping. | Updated in every phase that touches personal data. |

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
- In Phase 2, `ParticipantIdentity` is **not shown in the Django admin** at all. Masked display (last three
  characters only) and an audit-logged "reveal" action arrive in Phase 3.
- Phase 3 adds role-limited access (SPEC.md §7): Field Mentors see only their assigned areas, and
  Government Viewers see only aggregates, with groups smaller than five suppressed.

## Demo accounts

With `DEMO_MODE=True`, `seed_demo` creates one account per role on `example.org` with the password from
`DEMO_USER_PASSWORD`. All demo data is synthetic. Never enable demo mode on a deployment that holds real
data. See [ADR 0007](adr/0007-demo-mode.md).
