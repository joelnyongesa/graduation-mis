"""Write operations for monitoring.

Log only codes and UUIDs, never names, national IDs or phone numbers (SPEC.md §8.3).
Graduation criteria are configuration, edited in the Django admin, so they have no service.
"""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import FieldErrors
from apps.participants.models import Household

from .models import OutcomeSurvey, SurveyRound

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
