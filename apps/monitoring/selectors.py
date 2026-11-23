"""Permission-scoped reads of mentor visits, surveys and graduation results (ADR 0010, 0012)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from django.db.models import QuerySet

from apps.core.models import Programme
from apps.core.permissions import Capability
from apps.core.selectors import membership_with, scope_to_membership
from apps.participants.selectors import households_for_user

from .graduation import GraduationResult, evaluate_household
from .models import MentorVisit, OutcomeSurvey

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

RECORDS = Capability.VIEW_PARTICIPANT_NAMES


def mentor_visits_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[MentorVisit]:
    """Visits to the businesses the user may see."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return MentorVisit.objects.none()
    visits = MentorVisit.objects.filter(business__programme=programme).select_related(
        "business", "mentor"
    )
    return scope_to_membership(
        visits, membership, area_field="business__owners__household__area"
    ).distinct()


def outcome_surveys_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[OutcomeSurvey]:
    """Surveys of the households the user may see."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return OutcomeSurvey.objects.none()
    surveys = OutcomeSurvey.objects.filter(household__programme=programme).select_related(
        "household"
    )
    return scope_to_membership(surveys, membership, area_field="household__area")


def graduation_result_for_user(
    user: User | AnonymousUser, programme: Programme, household_id: UUID | str
) -> GraduationResult | None:
    """The household's graduation evaluation, or None if the user may not see the household."""
    household = households_for_user(user, programme).filter(pk=household_id).first()
    return None if household is None else evaluate_household(household)
