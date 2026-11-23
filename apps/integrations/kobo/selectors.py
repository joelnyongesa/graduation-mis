"""Permission-scoped reads of raw submissions for the support page (SPEC.md §12, ADR 0015)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Q, QuerySet

from apps.core.models import Programme
from apps.core.permissions import Capability, has_capability

from .models import FormMapping, RawSubmission

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

SUPPORT = Capability.EDIT_PROGRAMME_CONFIG  # Programme Admins run the support page


def submissions_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[RawSubmission]:
    """The programme's raw submissions, for Programme Admins only; none for anyone else.

    Includes submissions whose mapping was deleted but whose form slug still belongs to the
    programme. Never select payload values for display: they may hold personal data.
    """
    if not has_capability(user, programme, SUPPORT):
        return RawSubmission.objects.none()
    slugs = FormMapping.objects.filter(programme=programme).values("form_slug")
    return RawSubmission.objects.filter(
        Q(mapping__programme=programme) | Q(mapping__isnull=True, form_slug__in=slugs)
    ).order_by("-created_at")
