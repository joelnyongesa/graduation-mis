"""Write operations for households and participants.

Log only codes and UUIDs, never names, national IDs or phone numbers (SPEC.md §8.3).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from auditlog.context import set_actor
from auditlog.models import LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, CodeEntity, FieldErrors, Programme, User
from apps.core.permissions import Capability, require
from apps.core.schemas import validate_eligibility_answers
from apps.core.selectors import scope_to_membership
from apps.core.services import next_code
from apps.monitoring.models import MentorVisit

from .models import (
    Cohort,
    ConsentRecord,
    ExitReason,
    Household,
    Participant,
    ParticipantIdentity,
    ParticipantStatus,
)

logger = logging.getLogger(__name__)


def compute_eligibility_score(questions: dict[str, Any], answers: dict[str, Any]) -> int:
    """Sum the points earned by `answers`. Pure; both arguments must already be valid.

    A boolean question scores its points when the answer is true; a choice question scores the
    points of the chosen option.
    """
    score = 0
    for question in questions["questions"]:
        answer = answers[question["key"]]
        if question["type"] == "boolean":
            score += question["points"] if answer else 0
        else:
            score += next(o["points"] for o in question["options"] if o["value"] == answer)
    return score


@transaction.atomic
def register_household(
    *,
    programme: Programme,
    area: AdminArea,
    size: int,
    eligibility_answers: dict[str, Any],
) -> Household:
    """Create a household with a new code and its eligibility score.

    Rules: the area is in the programme at its lowest level; the answers answer exactly the
    programme's eligibility questions (ADR 0008).
    """
    household = Household(
        programme=programme, area=area, size=size, eligibility_answers=eligibility_answers
    )
    # Validate the answers before scoring, so scoring never sees malformed input.
    validate_eligibility_answers(programme.eligibility_questions, eligibility_answers)
    household.eligibility_score = compute_eligibility_score(
        programme.eligibility_questions, eligibility_answers
    )
    household.full_clean(exclude=["code"])  # the code is assigned only once data is valid
    household.code = next_code(programme=programme, entity=CodeEntity.HOUSEHOLD)
    household.save()
    logger.info("Registered household %s (%s)", household.code, household.pk)
    return household


@dataclass(frozen=True)
class PersonInput:
    """Who is being enrolled."""

    first_name: str
    last_name: str
    sex: str
    year_of_birth: int


@dataclass(frozen=True)
class IdentityInput:
    """Optional sensitive identifiers, stored apart in ParticipantIdentity."""

    national_id: str = ""
    phone_number: str = ""


@dataclass(frozen=True)
class ConsentInput:
    """The informed consent obtained before enrolment."""

    consent_version: str
    obtained_at: datetime
    obtained_by: User
    method: str


def _check_enrolment(
    household: Household, cohort: Cohort, person: PersonInput, consent: ConsentInput | None
) -> None:
    """Rules that span records (ADR 0008). Raises ValidationError listing every problem."""
    if consent is None:
        raise ValidationError(_("Consent must be recorded before a participant is enrolled."))
    programme = household.programme
    errors: FieldErrors = {}
    if cohort.programme_id != household.programme_id:
        errors["cohort"] = [_("The cohort belongs to another programme than the household.")]
    if consent.obtained_at > timezone.now():
        errors["obtained_at"] = [_("Consent cannot be obtained in the future.")]
    if not consent.obtained_by.memberships.filter(programme=programme).exists():
        errors["obtained_by"] = [_("Consent must be obtained by a member of the programme.")]
    this_year = timezone.localdate(timezone=ZoneInfo(programme.timezone)).year
    if person.year_of_birth > this_year:
        errors["year_of_birth"] = [_("The year of birth cannot be in the future.")]
    if errors:
        raise ValidationError(errors)


@transaction.atomic
def enrol_participant(
    *,
    household: Household,
    cohort: Cohort,
    person: PersonInput,
    identity: IdentityInput | None,
    consent: ConsentInput,
) -> Participant:
    """Enrol a participant together with their consent and, if given, their identity.

    A participant never exists without a consent record (SPEC.md §6.2). Everything is saved in
    one transaction, so any failure leaves nothing behind. The status starts as Enrolled.
    """
    _check_enrolment(household, cohort, person, consent)
    participant = Participant(
        household=household,
        cohort=cohort,
        first_name=person.first_name,
        last_name=person.last_name,
        sex=person.sex,
        year_of_birth=person.year_of_birth,
        status=ParticipantStatus.ENROLLED,
    )
    participant.full_clean(exclude=["code"])  # the code is assigned only once data is valid
    participant.code = next_code(programme=household.programme, entity=CodeEntity.PARTICIPANT)
    participant.save()

    record = ConsentRecord(
        participant=participant,
        consent_version=consent.consent_version,
        obtained_at=consent.obtained_at,
        obtained_by=consent.obtained_by,
        method=consent.method,
    )
    record.full_clean()
    record.save()

    if identity is not None:
        identity_row = ParticipantIdentity(
            participant=participant,
            national_id=identity.national_id,
            phone_number=identity.phone_number,
        )
        identity_row.full_clean()
        identity_row.save()

    logger.info(
        "Enrolled participant %s (%s) in household %s",
        participant.code,
        participant.pk,
        household.code,
    )
    return participant


class IdentityField(models.TextChoices):
    NATIONAL_ID = "national_id", _("National ID")
    PHONE_NUMBER = "phone_number", _("Phone number")


# Explicit readers, so a field name from a request never reaches getattr (SPEC.md §6.4, §20).
_IDENTITY_READERS: dict[IdentityField, Callable[[ParticipantIdentity], str]] = {
    IdentityField.NATIONAL_ID: lambda identity: identity.national_id,
    IdentityField.PHONE_NUMBER: lambda identity: identity.phone_number,
}

REVEAL_EVENT = "reveal_identity"


class RevealReason(models.TextChoices):
    """Why identity data was revealed; stored in the audit entry (wireframe board 05)."""

    VERIFY_DISBURSEMENT = "verify_disbursement", _("Verify identity before disbursement")
    PARTICIPANT_REQUEST = "participant_request", _("Respond to participant request")
    DATA_CORRECTION = "data_correction", _("Data quality correction")


@transaction.atomic
def reveal_identity(
    *,
    user: User,
    participant: Participant,
    field: IdentityField,
    reason: RevealReason | str = "",
) -> str:
    """Return one identity value in full; audit-log who saw which field and why, never the value.

    Requires REVEAL_IDENTITY in the participant's programme and the participant within the user's
    scope; otherwise raises PermissionDenied and logs nothing. Raises ValidationError if the
    participant has no identity record. The audit entry is written before the value is returned,
    so a value is never shown without its entry.
    """
    programme = participant.household.programme
    membership = require(user, programme, Capability.REVEAL_IDENTITY)
    # Defence in depth: no role with REVEAL_IDENTITY is area-scoped today, but if one ever is,
    # it must not reveal outside its areas.
    in_scope = scope_to_membership(
        Participant.objects.filter(pk=participant.pk, household__programme=programme),
        membership,
        area_field="household__area",
    )
    if not in_scope.exists():
        raise PermissionDenied
    identity = ParticipantIdentity.objects.filter(participant=participant).first()
    if identity is None:
        raise ValidationError(_("This participant has no identity record."), code="no_identity")
    value = _IDENTITY_READERS[IdentityField(field)](identity)
    LogEntry.objects.log_create(
        participant,
        force_log=True,
        action=LogEntry.Action.ACCESS,
        actor=user,
        additional_data={
            "event": REVEAL_EVENT,
            "field": IdentityField(field).value,
            # An unknown reason raises ValueError here, before anything is returned.
            "reason": RevealReason(reason).value if reason else "",
        },
    )
    logger.info("Identity field %s revealed for participant %s", field, participant.code)
    return value


ANONYMISED = "ANONYMISED"


def _require_in_scope(by: User, participant: Participant) -> None:
    """ENROL_PARTICIPANT in the participant's programme, and the participant within scope."""
    programme = participant.household.programme
    membership = require(by, programme, Capability.ENROL_PARTICIPANT)
    in_scope = scope_to_membership(
        Participant.objects.filter(pk=participant.pk, household__programme=programme),
        membership,
        area_field="household__area",
    )
    if not in_scope.exists():
        raise PermissionDenied


@transaction.atomic
def anonymise_participant(participant: Participant, reason: str, *, by: User) -> Participant:
    """Exit a participant and anonymise them (SPEC.md §8.7).

    Names become ANONYMISED, the ParticipantIdentity row (national ID, phone) is deleted, the
    status becomes Exited with `reason`, and `anonymised_at` is set. Notes of mentor visits to
    the participant's businesses are cleared, and stored Kobo payloads that hold their data are
    redacted (ADR 0017). Household, business, savings and survey records are kept for
    statistics. Requires ENROL_PARTICIPANT (the roles that enrol are the roles that exit).
    Cannot be undone; a second call raises ValidationError.
    """
    # Imported here: kobo's processors import this module, so a top-level import is circular.
    from apps.integrations.kobo.services import redact_submissions_for_participant

    _require_in_scope(by, participant)
    locked = Participant.objects.select_for_update().get(pk=participant.pk)
    if locked.anonymised_at is not None:
        raise ValidationError(_("This participant is already anonymised."), code="anonymised")
    exit_reason = ExitReason(reason)  # ValueError for an unknown reason
    locked.first_name = ANONYMISED
    locked.last_name = ANONYMISED
    locked.status = ParticipantStatus.EXITED
    locked.exit_reason = exit_reason
    locked.anonymised_at = timezone.now()
    locked.full_clean()
    with set_actor(by):
        ParticipantIdentity.objects.filter(participant=locked).delete()
        locked.save()
        cleared = _clear_visit_notes(locked)
    redacted = redact_submissions_for_participant(locked)
    logger.info(
        "Participant %s exited (%s) and anonymised; %s visit notes cleared, %s payloads redacted",
        locked.code,
        exit_reason.value,
        cleared,
        redacted,
    )
    participant.refresh_from_db()
    return participant


def _clear_visit_notes(participant: Participant) -> int:
    """Empty the notes of every visit to a business the participant owns. Returns the count.

    Notes are free text and may name the owners, so they go with the names (ADR 0017). Each
    visit is saved on its own so the change is audit-logged (the log masks the old text).
    """
    visits = (
        MentorVisit.objects.select_for_update(of=("self",))
        .filter(business__owners=participant)
        .exclude(notes="")
    )
    cleared = 0
    for visit in visits:
        visit.notes = ""
        visit.save(update_fields=["notes", "updated_at"])
        cleared += 1
    return cleared


@transaction.atomic
def withdraw_consent(participant: Participant, *, by: User) -> Participant:
    """Record that consent was withdrawn, then exit and anonymise the participant (§8.8)."""
    _require_in_scope(by, participant)
    record = (
        ConsentRecord.objects.select_for_update()
        .filter(participant=participant, withdrawn_at__isnull=True)
        .order_by("-obtained_at")
        .first()
    )
    if record is None:
        raise ValidationError(_("There is no current consent to withdraw."), code="no_consent")
    record.withdrawn_at = max(timezone.now(), record.obtained_at)
    record.full_clean()
    with set_actor(by):
        record.save(update_fields=["withdrawn_at", "updated_at"])
    logger.info("Consent withdrawn for participant %s", participant.code)
    return anonymise_participant(participant, ExitReason.CONSENT_WITHDRAWN, by=by)
