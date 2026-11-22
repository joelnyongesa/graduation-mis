# 0006. Store raw submissions, then process

## Status

Accepted — 2026-11-22

## Context

Field data arrives from KoboToolbox/ODK as HTTP POSTs (household enrolment, mentor visits, outcome
surveys). Senders may retry, so the same submission can arrive more than once. Payloads can be malformed or
fail validation, and mapping rules can be wrong. If the system processes a payload and fails without
keeping it, the data is lost and support staff cannot see what happened.

## Decision

The ingestion endpoint `POST /api/v1/integrations/kobo/<form_slug>/` will:

1. Authenticate the `X-Ingest-Token` header with a constant-time comparison (`hmac.compare_digest`)
   against the token for that form mapping. Wrong token → **401**.
2. **Store first:** save a `RawSubmission` with `source`, `form_slug`, `submission_uuid` (from `_uuid` or
   `meta/instanceID`), the full `payload` and `status="received"`, before any processing.
3. **Idempotency:** a database unique constraint on `(source, submission_uuid)`. A repeat submission returns
   **200** with `status="duplicate"` and does nothing else.
4. **Process** inside `transaction.atomic()`: map fields using the `FormMapping`, validate, then create or
   update records through the normal services.
5. **On failure:** set `status="rejected"`, store `error_detail`, return **422** with the standard error
   format. Bad data never causes a 500.
6. **Reprocess:** `reprocess_submissions --status rejected [--form <slug>]` retries stored submissions, for
   example after a mapping is fixed.
7. Support staff see `RawSubmission` records in the admin, filtered by status.

## Consequences

- No submission is lost once it reaches the endpoint, even if processing fails.
- Retries from the sender are safe; the database constraint guarantees it even under concurrent requests.
- Support staff can diagnose and fix rejected data without developer access to logs.
- Raw payloads contain personal data and are stored as-is. They need the same access restriction,
  retention and anonymisation rules as other personal data. TODO(verify): retention period for raw
  payloads.
- `RawSubmission` is not audit-logged (it is itself a log), so it must not be edited in place except by the
  processing code.
- Storage grows with every submission. A retention or purge policy will be needed.

## Alternatives considered

- **Process directly, no raw store.** Rejected: failures lose data and duplicates are hard to detect.
- **Queue the payload for background processing.** Rejected: needs a task queue
  ([ADR 0004](0004-no-task-queue.md)).
- **Deduplicate in code only (check, then insert).** Rejected: race conditions under concurrent retries; the
  database constraint is required.
