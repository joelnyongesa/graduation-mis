"""Write operations for programme configuration and memberships."""

from __future__ import annotations

from collections.abc import Iterable

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from .models import AdminArea, Programme, ProgrammeMembership, Role


def validate_membership_areas(
    *, programme: Programme, role: str, areas: Iterable[AdminArea]
) -> None:
    """Field Mentors need at least one area; every area must belong to the programme (ADR 0008)."""
    areas = list(areas)
    if role == Role.FIELD_MENTOR and not areas:
        raise ValidationError({"areas": _("A Field Mentor must be assigned at least one area.")})
    if any(area.programme_id != programme.pk for area in areas):
        raise ValidationError({"areas": _("Every area must belong to the membership's programme.")})


@transaction.atomic
def set_membership_areas(membership: ProgrammeMembership, areas: Iterable[AdminArea]) -> None:
    """Replace a membership's areas after checking them."""
    areas = list(areas)
    validate_membership_areas(programme=membership.programme, role=membership.role, areas=areas)
    membership.areas.set(areas)
