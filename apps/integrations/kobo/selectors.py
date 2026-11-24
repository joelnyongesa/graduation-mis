"""Permission-scoped reads of raw submissions for the support page (§12, ADR 0015, ADR 0016)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

from django.db.models import Count, Q, QuerySet, Sum

from apps.core.models import Programme
from apps.core.permissions import Capability, has_capability

from .fields import PERSONAL_FIELDS, REDACTED
from .models import FormMapping, RawSubmission, SubmissionStatus

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

SUPPORT = Capability.EDIT_PROGRAMME_CONFIG  # Programme Admins run the support page
HIDDEN = "[hidden]"


def submissions_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[RawSubmission]:
    """The programme's raw submissions, for Programme Admins only; none for anyone else.

    Includes submissions whose mapping was deleted but whose form slug still belongs to the
    programme. Never show payload values directly: use `payload_for_display`.
    """
    if not has_capability(user, programme, SUPPORT):
        return RawSubmission.objects.none()
    slugs = FormMapping.objects.filter(programme=programme).values("form_slug")
    return RawSubmission.objects.filter(
        Q(mapping__programme=programme) | Q(mapping__isnull=True, form_slug__in=slugs)
    ).order_by("-created_at")


def form_slugs_for_user(user: User | AnonymousUser, programme: Programme) -> list[str]:
    """The programme's Kobo form slugs, for the form filter; none without SUPPORT."""
    if not has_capability(user, programme, SUPPORT):
        return []
    return list(
        FormMapping.objects.filter(programme=programme)
        .order_by("form_slug")
        .values_list("form_slug", flat=True)
    )


@dataclass(frozen=True)
class SubmissionSummary:
    """Counts for the status tiles on board 11."""

    processed: int
    duplicate: int
    rejected: int
    received: int


def submission_summary(submissions: QuerySet[RawSubmission], since: datetime) -> SubmissionSummary:
    """Status counts for submissions received since `since`; duplicates are counted repeats."""
    totals = submissions.filter(created_at__gte=since).aggregate(
        processed=Count("pk", filter=Q(status=SubmissionStatus.PROCESSED)),
        rejected=Count("pk", filter=Q(status=SubmissionStatus.REJECTED)),
        received=Count("pk", filter=Q(status=SubmissionStatus.RECEIVED)),
        duplicate=Sum("duplicate_count"),
    )
    return SubmissionSummary(
        processed=totals["processed"],
        duplicate=totals["duplicate"] or 0,
        rejected=totals["rejected"],
        received=totals["received"],
    )


def _personal_keys(submission: RawSubmission) -> set[str] | None:
    """Payload keys that hold personal data, or None when the form mapping is unknown."""
    mapping = (
        submission.mapping or FormMapping.objects.filter(form_slug=submission.form_slug).first()
    )
    if mapping is None:
        return None
    field_map: dict[str, Any] = mapping.field_map if isinstance(mapping.field_map, dict) else {}
    return {str(field_map[f]) for f in PERSONAL_FIELDS if f in field_map}


def payload_for_display(submission: RawSubmission) -> str:
    """The payload as indented JSON with personal values replaced by "[hidden]" (ADR 0016).

    Values already redacted after processing stay "[redacted]". If the form mapping is unknown,
    every value is hidden, because the personal keys cannot be told apart.
    """
    payload = submission.payload if isinstance(submission.payload, dict) else {}
    personal = _personal_keys(submission)
    shown: dict[str, Any] = {}
    for key, value in payload.items():
        if value == REDACTED:
            shown[key] = value
        elif personal is None or key in personal:
            shown[key] = HIDDEN
        else:
            shown[key] = value
    return json.dumps(shown, indent=2, ensure_ascii=False, default=str)
