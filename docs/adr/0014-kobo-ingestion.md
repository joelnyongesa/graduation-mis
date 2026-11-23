# 0014. Kobo/ODK ingestion: store first, process once, explain every rejection

## Status

Accepted — 2026-11-23

## Context

Field staff collect enrolments, mentor visits and outcome surveys in KoboToolbox/ODK. Kobo's REST
service POSTs each submission as JSON to a URL we give it, and **retries** when it does not get a 2xx
answer. SPEC.md §10.1 fixes the flow: authenticate with `X-Ingest-Token`, store the raw submission
first, deduplicate on the submission UUID, process inside a transaction, reject bad data with 422 (never
500), and allow reprocessing. ADR 0006 records why we store before processing.

`apps/integrations/kobo/` is a Joel-owned module (SPEC.md §2): the tests and this design note come
first, in their own commit; the implementation follows in a separate commit so it can be rewritten by
hand.

Open points that §10.1 leaves to us: how the token is stored, how a form's fields map to ours, who the
acting user is (Kobo knows nothing of our users), what happens to a payload without a UUID, and what to
do with personal data held in raw payloads.

## Decision

**Models** (app label `kobo`)

- `FormMapping`: `programme`, `form_slug` (unique; it is the URL), `target` (`household_enrolment`,
  `mentor_visit`, `outcome_survey`), `field_map` (JSON: *our field → payload key*), `token_hash`,
  `is_active`. `field_map` is validated on save: only fields known for the target are allowed, and every
  required field must be mapped. For enrolment, the eligibility fields are `eligibility.<question key>`,
  taken from the programme's own questions, so Kenya and Kaduna differ only in configuration.
- `RawSubmission`: `source` (`kobo`), `form_slug`, `mapping` (nullable), `submission_uuid` (nullable),
  `payload` (JSON), `status` (`received`, `processed`, `rejected`), `error_detail` (JSON),
  `processed_at`, `record_type` and `record_id` (what it created). `UniqueConstraint(source,
  submission_uuid)`. Not audit-logged: it is itself a log (§6).

**Token.** Only a SHA-256 hash of the token is stored. The view hashes the presented token and compares
with `hmac.compare_digest`. A token is generated with `secrets.token_urlsafe(32)` and shown once
(`manage.py rotate_ingest_token --form <slug>` or the admin action). Rotating replaces the hash, so the
old token stops working immediately. A fast hash is enough: the token is 256 random bits, not a password.

**Request flow** (`POST /api/v1/integrations/kobo/<form_slug>/`)

1. No active mapping for the slug → **404**. Missing or wrong token → **401**. Nothing is stored.
2. Body is not a JSON object → **400**. Nothing is stored (there is nothing to keep).
3. Read the UUID from `_uuid`, else `meta/instanceID` (prefix `uuid:` removed). Insert the
   `RawSubmission` with `status=received` inside a savepoint.
   - The insert hits the unique constraint → **200** `{"status": "duplicate"}`. Nothing else happens,
     whatever the earlier copy's status (rejected copies are fixed with `reprocess_submissions`).
   - No UUID at all → stored, then rejected (step 5), so support can see it.
4. Process inside `transaction.atomic()`: pick the payload values named by `field_map`, convert them
   (dates, decimals, integers, yes/no booleans), find related records by code, then call the normal
   services (`register_household` + `enrol_participant`, `record_mentor_visit`,
   `record_outcome_survey`). Success → `processed`, `record_type`/`record_id` set → **201**.
5. Any `ValidationError` or mapping problem → the transaction rolls back, the submission becomes
   `rejected` with `error_detail = {"field": ["problem"]}` → **422** in the §9 error format.
   Unexpected exceptions are bugs: they are not caught, and the submission stays `received` so it can be
   reprocessed after the fix.

**Acting user.** Each mapping maps `actor_email` to a payload field (for example Kobo's
`_submitted_by` account set to the staff email). The user must exist and be a member of the
programme; services then apply their own rules (a mentor visit needs a Field Mentor covering the
business). No user is invented.

**No throttling and no session/API-key auth on this endpoint.** The token is the authentication. Kobo
resends backlogs in bursts; a 429 would only cause more retries.

**Personal data in raw payloads.** Enrolment payloads contain names, national ID and phone. After an
enrolment is processed, the values of `first_name`, `last_name`, `national_id` and `phone_number` in the
stored payload are replaced with `[redacted]`: the data now lives in its proper, access-controlled tables.
Rejected payloads keep them until fixed. The admin never shows payload values, only the keys and the
error. Logs carry the submission id, form slug and status only.

**Reprocessing.** `manage.py reprocess_submissions --status rejected [--form <slug>]` runs step 4–5
again for `received` or `rejected` submissions; `processed` ones are never touched. The admin has the
same action.

## Consequences

- A Kobo retry can never create a second record, even if two copies arrive at once (the database
  constraint decides).
- Support staff (L1/L2) work from the admin list: status, form, error per field, reprocess.
- Adding a form type means a new target, its field list and one processor function.
- TODO(Phase 8): anonymising a participant must also redact any raw payload still holding their data,
  and rejected submissions need a retention limit.

## Alternatives considered

- **Store the token in plain text.** Simpler, but a database dump would let anyone post submissions.
- **Process first, store only on success.** Loses failed submissions, which are the ones support needs.
- **Kobo's own UUID as our primary key.** Breaks for payloads without one and couples our keys to Kobo.
- **A fixed "integration" user as actor.** Hides who collected the data and bypasses area rules.
- **A JSONPath library for `field_map`.** Kobo JSON is flat (`group/question` keys), so exact key
  lookup is enough and adds no dependency.
