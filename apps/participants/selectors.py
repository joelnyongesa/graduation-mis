"""Permission-scoped reads of households and participants (SPEC.md §7, ADR 0010).

Every function takes the requesting user and filters by programme and, for Field Mentors, by
their area subtrees. Government Viewers get no record-level data from here; they read aggregates.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from django.db import models
from django.db.models import Count, QuerySet
from django.utils.translation import gettext_lazy as _

from apps.core.masking import mask_value
from apps.core.models import Programme, ProgrammeMembership, Role
from apps.core.permissions import (
    AGGREGATE_ONLY_ROLES,
    Capability,
    capabilities_of,
    get_membership,
    has_capability,
    require,
)
from apps.core.selectors import scope_to_membership
from apps.core.suppression import Cell, SuppressedTable, suppress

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


class Breakdown(models.TextChoices):
    """The ways participant counts can be grouped. Each maps to a fixed field path in code."""

    COHORT = "cohort", _("Cohort")
    SEX = "sex", _("Sex")
    STATUS = "status", _("Status")
    TOP_AREA = "top_area", _("Top-level area")


def _top_area_path(programme: Programme) -> str:
    # Households sit at the lowest level, so the top-level area is that many parents up.
    return "household__area" + "__parent" * (len(programme.admin_level_names) - 1) + "__name"


_BREAKDOWN_PATHS: dict[Breakdown, Callable[[Programme], str]] = {
    Breakdown.COHORT: lambda programme: "cohort__name",
    Breakdown.SEX: lambda programme: "sex",
    Breakdown.STATUS: lambda programme: "status",
    Breakdown.TOP_AREA: _top_area_path,
}


def _exact(counts: dict[str, int]) -> SuppressedTable:
    return SuppressedTable(
        rows=tuple(Cell(label=label, value=n, suppressed=False) for label, n in counts.items()),
        total=sum(counts.values()),
        total_suppressed=False,
    )


def participant_counts_for_user(
    user: User | AnonymousUser, programme: Programme, *, by: Breakdown | str
) -> SuppressedTable:
    """Participant counts grouped by `by`, within the user's scope (ADR 0011).

    Requires VIEW_DASHBOARD (raises PermissionDenied). Government Viewers get small-number
    suppression; other roles get exact counts. Raises ValueError for an unknown breakdown.
    """
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    path = _BREAKDOWN_PATHS[Breakdown(by)](programme)
    participants = scope_to_membership(
        Participant.objects.filter(household__programme=programme),
        membership,
        area_field="household__area",
    )
    rows = participants.values(path).annotate(n=Count("pk")).order_by(path)
    counts = {str(row[path]): row["n"] for row in rows}
    if Role(membership.role) in AGGREGATE_ONLY_ROLES:
        return suppress(counts)
    return _exact(counts)
