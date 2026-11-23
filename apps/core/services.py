"""Write operations for programme configuration, memberships and record codes."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import AdminArea, CodeEntity, CodeSequence, Programme, ProgrammeMembership, Role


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


MAX_CODE_NUMBER = 999_999


@transaction.atomic
def next_code(*, programme: Programme, entity: CodeEntity, on: date | None = None) -> str:
    """Return the next human-readable code, e.g. KEN-2026-000123 (ADR 0009).

    The year is `on` (default: today in the programme's time zone). Numbering restarts each
    year. The sequence row is locked until the caller's transaction ends, so concurrent calls
    never get the same number. A rolled-back transaction leaves a gap; codes are identifiers,
    not accounting numbers, so gaps are acceptable.
    """
    if on is None:
        on = timezone.localdate(timezone=ZoneInfo(programme.timezone))
    key: dict[str, Any] = {"programme": programme, "entity": entity, "year": on.year}
    CodeSequence.objects.get_or_create(**key)
    sequence = CodeSequence.objects.select_for_update().get(**key)
    if sequence.last_value >= MAX_CODE_NUMBER:
        raise ValidationError(
            _("No codes left for %(entity)s in %(year)s."),
            params={"entity": entity, "year": on.year},
        )
    sequence.last_value += 1
    sequence.save(update_fields=["last_value", "updated_at"])
    return f"{programme.code_prefix}-{on.year}-{sequence.last_value:06d}"
