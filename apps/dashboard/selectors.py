"""Read queries for the dashboard (SPEC.md §12, ADR 0015).

Record pages reuse the apps' `*_for_user` selectors. This module adds the overview figures, which
span apps. Every figure is limited to the user's scope (Field Mentors: their areas), and for
Government Viewers small counts are suppressed (ADR 0011): 1–4 is shown as "<5".
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from django.db.models import Count, Q, QuerySet, Sum

from apps.core.models import Programme, ProgrammeMembership, Role
from apps.core.permissions import AGGREGATE_ONLY_ROLES, Capability, capabilities_of, require
from apps.core.selectors import scope_to_membership
from apps.core.suppression import SUPPRESSION_THRESHOLD
from apps.livelihoods.models import (
    Business,
    BusinessStatus,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
)
from apps.participants.models import Participant, ParticipantStatus

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User


@dataclass(frozen=True)
class Figure:
    """A count that may be hidden. `value` is None when suppressed."""

    value: int | None

    @property
    def suppressed(self) -> bool:
        return self.value is None


@dataclass(frozen=True)
class CohortRow:
    cohort: str
    participants: Figure
    graduated: Figure
    rate: Decimal | None  # percent, one decimal; None when it would reveal a small group


@dataclass(frozen=True)
class Overview:
    participants: Figure
    active_businesses: Figure
    savings_total: Decimal | None  # None when the scope is too small to show money totals
    disbursed_total: Decimal | None
    cohorts: tuple[CohortRow, ...]
    aggregate_only: bool


def _small(n: int) -> bool:
    return 0 < n < SUPPRESSION_THRESHOLD


def _count(n: int, *, aggregate_only: bool) -> Figure:
    return Figure(None if aggregate_only and _small(n) else n)


def _cohort_row(name: str, total: int, graduated: int, *, aggregate_only: bool) -> CohortRow:
    """Hide the cohort size if small, and the graduate count if it or its complement is small
    (otherwise "3 of 20 graduated" or "17 of 20" would single people out)."""
    hide_total = aggregate_only and _small(total)
    hide_graduated = aggregate_only and (
        hide_total or _small(graduated) or _small(total - graduated)
    )
    rate = None
    if total and not hide_graduated:
        rate = (Decimal(graduated) * 100 / Decimal(total)).quantize(Decimal("0.1"))
    return CohortRow(
        cohort=name,
        participants=Figure(None if hide_total else total),
        graduated=Figure(None if hide_graduated else graduated),
        rate=rate,
    )


def scoped_participants(membership: ProgrammeMembership) -> QuerySet[Participant]:
    """Participants in the membership's scope (any status)."""
    participants = Participant.objects.filter(household__programme=membership.programme)
    return scope_to_membership(participants, membership, area_field="household__area")


def scoped_businesses(membership: ProgrammeMembership) -> QuerySet[Business]:
    """Businesses in scope, without duplicates from the owner join."""
    businesses = Business.objects.filter(programme=membership.programme)
    scoped = scope_to_membership(businesses, membership, area_field="owners__household__area")
    return Business.objects.filter(pk__in=scoped.values("pk"))


def overview_for_user(user: User | AnonymousUser, programme: Programme) -> Overview:
    """The overview figures (§12). Requires VIEW_DASHBOARD; raises PermissionDenied."""
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    aggregate_only = Role(membership.role) in AGGREGATE_ONLY_ROLES
    participants = scoped_participants(membership)
    businesses = scoped_businesses(membership)

    total = participants.count()
    cohort_rows = (
        participants.values("cohort__name", "cohort__start_date")
        .annotate(
            total=Count("pk"),
            graduated=Count("pk", filter=Q(status=ParticipantStatus.GRADUATED)),
        )
        .order_by("cohort__start_date", "cohort__name")
    )
    savings = scope_to_membership(
        SavingsEntry.objects.filter(group__programme=programme, entry_type=SavingsEntryType.SAVING),
        membership,
        area_field="group__area",
    ).aggregate(total=Sum("amount"))["total"]
    disbursed = Disbursement.objects.filter(business__in=businesses).aggregate(total=Sum("amount"))[
        "total"
    ]

    show_money = not (aggregate_only and total < SUPPRESSION_THRESHOLD)
    return Overview(
        participants=_count(total, aggregate_only=aggregate_only),
        active_businesses=_count(
            businesses.filter(status=BusinessStatus.ACTIVE).count(), aggregate_only=aggregate_only
        ),
        savings_total=(savings or Decimal("0")) if show_money else None,
        disbursed_total=(disbursed or Decimal("0")) if show_money else None,
        cohorts=tuple(
            _cohort_row(
                row["cohort__name"], row["total"], row["graduated"], aggregate_only=aggregate_only
            )
            for row in cohort_rows
        ),
        aggregate_only=aggregate_only,
    )


def dashboard_programmes_for_user(user: User | AnonymousUser) -> list[Programme]:
    """Active programmes where the user may see the dashboard, for the programme switcher."""
    if not user.is_authenticated or not user.is_active:
        return []
    memberships = ProgrammeMembership.objects.filter(
        user=user, programme__is_active=True
    ).select_related("programme")
    return sorted(
        (m.programme for m in memberships if Capability.VIEW_DASHBOARD in capabilities_of(m)),
        key=lambda p: p.name,
    )
