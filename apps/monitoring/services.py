"""Write operations for monitoring.

Log only codes and UUIDs, never names, national IDs or phone numbers (SPEC.md §8.3).
Graduation criteria are configuration, edited in the Django admin, so they have no service.
The graduation engine is in graduation.py.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import FieldErrors, Role, User
from apps.core.permissions import get_membership
from apps.core.selectors import area_subtree_q
from apps.livelihoods.models import Business
from apps.participants.models import Household

from .models import CHECKLIST_ITEMS, MentorVisit, OutcomeSurvey, SurveyRound, VisitSource

logger = logging.getLogger(__name__)


@transaction.atomic
def record_outcome_survey(
    *,
    household: Household,
    round: SurveyRound,
    conducted_on: date,
    monthly_income: Decimal,
    monthly_savings: Decimal,
    asset_value: Decimal,
    food_secure: bool,
    children_in_school: bool | None,
) -> OutcomeSurvey:
    """Record one survey round for a household.

    Rules: one survey per round per household (the database constraint is the backstop); not
    conducted after today in the programme's time zone; amounts not negative.
    `children_in_school` is None when the household has no school-age children.
    """
    errors: FieldErrors = {}
    today = timezone.localdate(timezone=ZoneInfo(household.programme.timezone))
    if conducted_on > today:
        errors["conducted_on"] = [_("A survey cannot be conducted in the future.")]
    if OutcomeSurvey.objects.filter(household=household, round=round).exists():
        errors["round"] = [_("This household already has a survey for this round.")]
    if errors:
        raise ValidationError(errors)

    survey = OutcomeSurvey(
        household=household,
        round=round,
        conducted_on=conducted_on,
        monthly_income=monthly_income,
        monthly_savings=monthly_savings,
        asset_value=asset_value,
        food_secure=food_secure,
        children_in_school=children_in_school,
    )
    survey.full_clean()  # field validators reject negative amounts
    survey.save()
    logger.info("Recorded %s survey for household %s", survey.round, household.code)
    return survey


def _checklist_errors(checklist: Any) -> list[str]:
    if not isinstance(checklist, dict):
        return [str(_("The checklist must be an object of yes/no answers."))]
    problems = []
    missing = sorted(set(CHECKLIST_ITEMS) - checklist.keys())
    unknown = sorted(checklist.keys() - set(CHECKLIST_ITEMS))
    if missing:
        problems.append(str(_("Missing answers: %(keys)s.") % {"keys": ", ".join(missing)}))
    if unknown:
        problems.append(str(_("Unknown items: %(keys)s.") % {"keys": ", ".join(unknown)}))
    not_bool = sorted(
        k for k in CHECKLIST_ITEMS if k in checklist and not isinstance(checklist[k], bool)
    )
    if not_bool:
        problems.append(str(_("Answer yes or no for: %(keys)s.") % {"keys": ", ".join(not_bool)}))
    return problems


def business_in_mentor_scope(business: Business, mentor: User) -> bool:
    """True if `mentor` is a Field Mentor of the business's programme and any owner's household
    lies in the mentor's area subtree (ADR 0012)."""
    membership = get_membership(mentor, business.programme)
    if membership is None or membership.role != Role.FIELD_MENTOR:
        return False
    return (
        Business.objects.filter(pk=business.pk)
        .filter(area_subtree_q(membership.areas.all(), field="owners__household__area"))
        .exists()
    )


@transaction.atomic
def record_mentor_visit(
    *,
    business: Business,
    mentor: User,
    visited_on: date,
    checklist: dict[str, bool],
    notes: str = "",
    source: VisitSource = VisitSource.WEB,
) -> MentorVisit:
    """Record a field mentor's visit to a business.

    Rules: the mentor is a Field Mentor whose areas cover one of the owners' households; one
    visit per business per day; not in the future or before the business started; the
    checklist answers exactly the items in CHECKLIST_ITEMS with true or false.
    """
    errors: FieldErrors = {}
    if not business_in_mentor_scope(business, mentor):
        errors["mentor"] = [_("Only a field mentor covering this business's area can record it.")]
    today = timezone.localdate(timezone=ZoneInfo(business.programme.timezone))
    if visited_on > today:
        errors["visited_on"] = [_("A visit cannot be in the future.")]
    elif visited_on < business.start_date:
        errors["visited_on"] = [_("A visit cannot be before the business started.")]
    elif MentorVisit.objects.filter(business=business, visited_on=visited_on).exists():
        errors["visited_on"] = [_("This business already has a visit on this day.")]
    if problems := _checklist_errors(checklist):
        errors["checklist"] = list(problems)
    if errors:
        raise ValidationError(errors)

    visit = MentorVisit(
        business=business,
        mentor=mentor,
        visited_on=visited_on,
        checklist=checklist,
        notes=notes,
        source=source,
    )
    visit.full_clean()
    visit.save()
    logger.info("Recorded mentor visit %s for business %s", visit.pk, business.code)
    return visit
