"""Kobo ingestion: tokens, store-then-process, reprocessing (SPEC.md §10.1, ADR 0014).

Joel-owned module (SPEC.md §2): the tests in tests/integrations/kobo/ came first.
Logs carry the submission id, form slug, status and failing field names only, never values.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.monitoring.models import MentorVisit
from apps.participants.models import Participant

from .fields import PERSONAL_FIELDS, REDACTED, Target
from .models import FormMapping, RawSubmission, Source, SubmissionStatus
from .processors import PROCESSORS, RECORD_TYPES

logger = logging.getLogger(__name__)

DUPLICATE = "duplicate"


# --- tokens


def hash_token(token: str) -> str:
    """SHA-256 of the token. Tokens are 256 random bits, so a fast hash is enough."""
    return hashlib.sha256(token.encode()).hexdigest()


def set_ingest_token(mapping: FormMapping) -> str:
    """Give the mapping a new random token and return it. Only its hash is stored, so this is
    the one chance to copy it; the previous token stops working at once."""
    token = secrets.token_urlsafe(32)
    mapping.token_hash = hash_token(token)
    mapping.save(update_fields=["token_hash", "updated_at"])
    logger.info("Rotated the ingest token for Kobo form %s", mapping.form_slug)
    return token


def token_matches(mapping: FormMapping, token: str) -> bool:
    """Constant-time comparison of the presented token with the stored hash."""
    if not mapping.token_hash or not token:
        return False
    return hmac.compare_digest(hash_token(token), mapping.token_hash)


def find_active_mapping(form_slug: str) -> FormMapping | None:
    """The active mapping for a webhook URL slug, with its programme."""
    return (
        FormMapping.objects.select_related("programme")
        .filter(form_slug=form_slug, is_active=True, programme__is_active=True)
        .first()
    )


# --- ingestion


def submission_uuid_of(payload: dict[str, Any]) -> str | None:
    """Kobo's `_uuid`, else ODK's `meta/instanceID` without its `uuid:` prefix."""
    value = payload.get("_uuid") or payload.get("meta/instanceID")
    if not value:
        return None
    return str(value).strip().removeprefix("uuid:") or None


@dataclass(frozen=True)
class IngestResult:
    status: str  # "processed", "rejected" or "duplicate"
    submission: RawSubmission | None  # None for a duplicate


def ingest(mapping: FormMapping, payload: dict[str, Any]) -> IngestResult:
    """Store the payload first, then process it. A repeated UUID does nothing (§10.1)."""
    try:
        with transaction.atomic():  # a savepoint, so a duplicate does not spoil the caller
            submission = RawSubmission.objects.create(
                source=Source.KOBO,
                form_slug=mapping.form_slug,
                mapping=mapping,
                submission_uuid=submission_uuid_of(payload),
                payload=payload,
            )
    except IntegrityError:
        # Nothing else happens; the first copy only counts the repeat, for the support page.
        RawSubmission.objects.filter(
            source=Source.KOBO, submission_uuid=submission_uuid_of(payload)
        ).update(duplicate_count=F("duplicate_count") + 1, last_duplicate_at=timezone.now())
        logger.info("Duplicate Kobo submission on form %s ignored", mapping.form_slug)
        return IngestResult(status=DUPLICATE, submission=None)
    logger.info("Stored Kobo submission %s from form %s", submission.pk, mapping.form_slug)
    _process(submission, mapping)
    return IngestResult(status=submission.status, submission=submission)


def reprocess_submission(submission: RawSubmission) -> RawSubmission:
    """Process a received or rejected submission again, e.g. after fixing configuration.

    Raises ValueError for a processed submission: it has already created its record.
    """
    if submission.status == SubmissionStatus.PROCESSED:
        raise ValueError("A processed submission is never processed again.")
    mapping = submission.mapping or find_active_mapping(submission.form_slug)
    if mapping is None or not mapping.is_active:
        _reject(submission, {"form_slug": [str(_("No active form mapping for this form."))]})
    else:
        _process(submission, mapping)
    return submission


def _process(submission: RawSubmission, mapping: FormMapping) -> None:
    if submission.submission_uuid is None:
        _reject(submission, {"submission_uuid": [str(_("The payload has no _uuid."))]})
        return
    target = Target(mapping.target)
    try:
        with transaction.atomic():
            record = PROCESSORS[target](mapping, submission.payload)
    except ValidationError as error:
        _reject(submission, error_details(error))
        return
    submission.mapping = mapping
    submission.status = SubmissionStatus.PROCESSED
    submission.processed_at = timezone.now()
    submission.error_detail = {}
    submission.record_type = RECORD_TYPES[target]
    submission.record_id = record.pk
    submission.payload = _redacted(submission.payload, mapping)
    submission.save()
    logger.info(
        "Processed Kobo submission %s into %s %s",
        submission.pk,
        submission.record_type,
        record.pk,
    )


def _reject(submission: RawSubmission, details: dict[str, list[str]]) -> None:
    submission.status = SubmissionStatus.REJECTED
    submission.error_detail = details
    submission.save(update_fields=["status", "error_detail", "updated_at"])
    logger.warning(
        "Rejected Kobo submission %s from form %s; fields: %s",
        submission.pk,
        submission.form_slug,
        ", ".join(sorted(details)),
    )


def error_details(error: ValidationError) -> dict[str, list[str]]:
    """A ValidationError as {"field": ["problem", ...]}, JSON-ready."""
    if hasattr(error, "error_dict"):
        return {field: [str(m) for m in messages] for field, messages in error.message_dict.items()}
    return {"non_field_errors": [str(m) for m in error.messages]}


def _redacted(
    payload: dict[str, Any], mapping: FormMapping, fields: frozenset[str] = PERSONAL_FIELDS
) -> dict[str, Any]:
    """The payload with the values of our `fields` replaced, found through the form's mapping."""
    cleaned = dict(payload)
    for field in fields:
        key = mapping.field_map.get(field)
        if key and key in cleaned:
            cleaned[key] = REDACTED
    return cleaned


# --- data protection (ADR 0017)

NOTE_FIELDS = frozenset({"notes"})


@transaction.atomic
def redact_submissions_for_participant(participant: Participant) -> int:
    """Redact stored payloads that still hold a participant's data. Called on anonymisation.

    Processed submissions only: the enrolment that created the participant loses every
    personal value, and visits to the participant's businesses lose their notes. Received and
    rejected submissions are left to the retention limit (purge_rejected_submissions).
    Returns how many submissions changed; a second call changes nothing.
    """
    visits = MentorVisit.objects.filter(business__owners=participant).values("pk")
    submissions = (
        RawSubmission.objects.select_for_update(of=("self",))
        .select_related("mapping")
        .filter(status=SubmissionStatus.PROCESSED, mapping__isnull=False)
        .filter(
            Q(record_type=RECORD_TYPES[Target.HOUSEHOLD_ENROLMENT], record_id=participant.pk)
            | Q(record_type=RECORD_TYPES[Target.MENTOR_VISIT], record_id__in=visits)
        )
    )
    changed = 0
    for submission in submissions:
        if submission.mapping is None:  # excluded by the filter; narrows the type
            continue
        is_enrolment = submission.record_type == RECORD_TYPES[Target.HOUSEHOLD_ENROLMENT]
        fields = PERSONAL_FIELDS if is_enrolment else NOTE_FIELDS
        payload = _redacted(submission.payload, submission.mapping, fields)
        if payload != submission.payload:
            submission.payload = payload
            submission.save(update_fields=["payload", "updated_at"])
            changed += 1
    logger.info("Redacted %s Kobo payloads for participant %s", changed, participant.code)
    return changed


def purge_rejected_submissions(*, older_than_days: int, now: datetime | None = None) -> int:
    """Delete rejected submissions received more than `older_than_days` days ago.

    A rejected payload can hold personal data that never reached the proper tables, so it is
    kept only long enough for support to fix and reprocess it. Received and processed
    submissions are never deleted. Returns how many were deleted.
    """
    if older_than_days < 1:
        raise ValueError("older_than_days must be at least 1")
    cutoff = (now or timezone.now()) - timedelta(days=older_than_days)
    deleted, _ = RawSubmission.objects.filter(
        status=SubmissionStatus.REJECTED, created_at__lt=cutoff
    ).delete()
    logger.info("Purged %s rejected Kobo submissions older than %s days", deleted, older_than_days)
    return deleted
