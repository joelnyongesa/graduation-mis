"""Permission-scoped reads of businesses, disbursements and savings groups (ADR 0010, 0012).

Field Mentors see a business when any owner's household is in their areas, and a savings group
when its area is in their areas. Government Viewers get no records here.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from django.db.models import (
    Count,
    DecimalField,
    Max,
    OuterRef,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce

from apps.core.models import Programme
from apps.core.permissions import Capability
from apps.core.selectors import membership_with, scope_to_membership

from .models import (
    Business,
    BusinessOwner,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroup,
    SavingsGroupMembership,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

RECORDS = Capability.VIEW_PARTICIPANT_NAMES  # record-level data shows participants' names


def businesses_for_user(user: User | AnonymousUser, programme: Programme) -> QuerySet[Business]:
    """Businesses the user may see, with their owners prefetched."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return Business.objects.none()
    businesses = Business.objects.filter(programme=programme)
    scoped = scope_to_membership(businesses, membership, area_field="owners__household__area")
    # Joining through owners can repeat a business that has two owners in scope.
    return scoped.distinct().prefetch_related("owners")


def disbursements_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[Disbursement]:
    """Disbursements of the businesses the user may see."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return Disbursement.objects.none()
    disbursements = Disbursement.objects.filter(business__programme=programme).select_related(
        "business", "recorded_by"
    )
    return scope_to_membership(
        disbursements, membership, area_field="business__owners__household__area"
    ).distinct()


def savings_groups_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[SavingsGroup]:
    """Savings groups the user may see; for Field Mentors, those in their areas."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return SavingsGroup.objects.none()
    groups = SavingsGroup.objects.filter(programme=programme).select_related("area")
    return scope_to_membership(groups, membership, area_field="area")


# --- read helpers for the dashboard (wireframes 07, 08, 09, 13; ADR 0016)


def _per_business(queryset: QuerySet[Any], value: Any) -> Subquery:
    """One aggregate per business as a subquery, so several never multiply each other's rows."""
    return Subquery(
        queryset.filter(business=OuterRef("pk")).values("business").annotate(v=value).values("v")
    )


def with_business_facts(businesses: QuerySet[Business]) -> QuerySet[Business]:
    """Annotate seed capital disbursed, tranche count, owner count, visit count and last visit."""
    from apps.monitoring.models import MentorVisit  # monitoring depends on livelihoods

    money = DecimalField(max_digits=14, decimal_places=2)
    return businesses.annotate(
        disbursed_total=Coalesce(
            _per_business(Disbursement.objects.all(), Sum("amount")), Value(0), output_field=money
        ),
        tranche_count=Coalesce(_per_business(Disbursement.objects.all(), Count("pk")), Value(0)),
        owner_count=Coalesce(_per_business(BusinessOwner.objects.all(), Count("pk")), Value(0)),
        visit_count=Coalesce(_per_business(MentorVisit.objects.all(), Count("pk")), Value(0)),
        last_visit=_per_business(MentorVisit.objects.all(), Max("visited_on")),
    )


def business_status_counts(businesses: QuerySet[Business]) -> dict[str, int]:
    """Businesses per status, counted once each even when the scope joins through owners."""
    rows = (
        Business.objects.filter(pk__in=businesses.values("pk"))
        .values("status")
        .annotate(n=Count("pk"))
    )
    return {row["status"]: row["n"] for row in rows}


@dataclass(frozen=True)
class MemberBalance:
    membership: SavingsGroupMembership
    saved: Decimal
    loan_balance: Decimal


@dataclass(frozen=True)
class GroupLedger:
    """Money in one savings group. Amounts are positive; the entry type sets the direction."""

    saved: Decimal
    issued: Decimal
    repaid: Decimal
    members: list[MemberBalance]
    active_members: int
    left_this_year: int

    @property
    def outstanding(self) -> Decimal:
        return max(self.issued - self.repaid, Decimal("0"))

    @property
    def cash_in_box(self) -> Decimal:
        return max(self.saved - self.outstanding, Decimal("0"))

    @property
    def open_loans(self) -> int:
        return sum(1 for m in self.members if m.loan_balance > 0)

    @property
    def loan_share(self) -> int:
        """Percent of savings out on loan, 0–100."""
        if self.saved <= 0:
            return 0
        return min(100, round(self.outstanding * 100 / self.saved))


def group_ledger(group: SavingsGroup, *, year: int) -> GroupLedger:
    """Totals and per-member balances for a group, in two queries."""
    totals: dict[tuple[Any, str], Decimal] = {
        (row["member"], row["entry_type"]): row["total"]
        for row in SavingsEntry.objects.filter(group=group)
        .values("member", "entry_type")
        .annotate(total=Sum("amount"))
    }

    def total(member: Any, kind: str) -> Decimal:
        return totals.get((member, kind), Decimal("0"))

    def group_total(kind: str) -> Decimal:
        return sum((v for (_, k), v in totals.items() if k == kind), Decimal("0"))

    memberships = list(
        SavingsGroupMembership.objects.filter(group=group)
        .select_related("participant")
        .order_by("left_on", "joined_on", "participant__code")
    )
    members = [
        MemberBalance(
            membership=m,
            saved=total(m.participant_id, SavingsEntryType.SAVING),
            loan_balance=max(
                total(m.participant_id, SavingsEntryType.LOAN_ISSUED)
                - total(m.participant_id, SavingsEntryType.LOAN_REPAID),
                Decimal("0"),
            ),
        )
        for m in memberships
    ]
    return GroupLedger(
        saved=group_total(SavingsEntryType.SAVING),
        issued=group_total(SavingsEntryType.LOAN_ISSUED),
        repaid=group_total(SavingsEntryType.LOAN_REPAID),
        members=members,
        active_members=sum(1 for m in memberships if m.left_on is None),
        left_this_year=sum(1 for m in memberships if m.left_on and m.left_on.year == year),
    )
