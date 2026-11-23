"""Permission-scoped reads of businesses, disbursements and savings groups (ADR 0010, 0012).

Field Mentors see a business when any owner's household is in their areas, and a savings group
when its area is in their areas. Government Viewers get no records here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import QuerySet

from apps.core.models import Programme
from apps.core.permissions import Capability
from apps.core.selectors import membership_with, scope_to_membership

from .models import Business, Disbursement, SavingsGroup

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
