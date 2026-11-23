"""Permission-scoped reads of households and participants (SPEC.md §7, ADR 0010).

Every function takes the requesting user and filters by programme and, for Field Mentors, by
their area subtrees. Government Viewers get no record-level data from here; they read aggregates.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from django.db.models import QuerySet

from apps.core.masking import mask_value
from apps.core.models import Programme, ProgrammeMembership
from apps.core.permissions import Capability, capabilities_of, get_membership, has_capability
from apps.core.selectors import scope_to_membership

from .models import Household, Participant, ParticipantIdentity

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User


def _membership_with(
    user: User | AnonymousUser, programme: Programme, capability: Capability
) -> ProgrammeMembership | None:
    membership = get_membership(user, programme)
    if capability not in capabilities_of(membership):
        return None
    return membership


def households_for_user(user: User | AnonymousUser, programme: Programme) -> QuerySet[Household]:
    """Households the user may see by name: none without VIEW_PARTICIPANT_NAMES."""
    membership = _membership_with(user, programme, Capability.VIEW_PARTICIPANT_NAMES)
    if membership is None:
        return Household.objects.none()
    households = Household.objects.filter(programme=programme).select_related("area")
    return scope_to_membership(households, membership, area_field="area")


def participants_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[Participant]:
    """Participants the user may see by name: none without VIEW_PARTICIPANT_NAMES."""
    membership = _membership_with(user, programme, Capability.VIEW_PARTICIPANT_NAMES)
    if membership is None:
        return Participant.objects.none()
    participants = Participant.objects.filter(household__programme=programme).select_related(
        "household", "household__area", "cohort"
    )
    return scope_to_membership(participants, membership, area_field="household__area")


def get_participant_for_user(
    user: User | AnonymousUser, programme: Programme, participant_id: UUID | str
) -> Participant | None:
    """One participant if the user may see it, else None (so views answer 404, not 403)."""
    return participants_for_user(user, programme).filter(pk=participant_id).first()


@dataclass(frozen=True)
class MaskedIdentity:
    """National ID and phone with all but the last three characters hidden."""

    national_id: str
    phone_number: str


def masked_identity_for_user(
    user: User | AnonymousUser, participant: Participant
) -> MaskedIdentity | None:
    """The participant's masked identity, or None without VIEW_IDENTITY_MASKED or no identity."""
    programme = participant.household.programme
    if not has_capability(user, programme, Capability.VIEW_IDENTITY_MASKED):
        return None
    identity = ParticipantIdentity.objects.filter(participant=participant).first()
    if identity is None:
        return None
    return MaskedIdentity(
        national_id=mask_value(identity.national_id),
        phone_number=mask_value(identity.phone_number),
    )
