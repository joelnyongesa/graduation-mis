"""Monitoring services: recording outcome surveys."""

import datetime as dt
import logging
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.monitoring.models import OutcomeSurvey, SurveyRound
from apps.monitoring.services import record_outcome_survey
from tests.factories import HouseholdFactory, ParticipantFactory
from tests.monitoring.factories import OutcomeSurveyFactory

pytestmark = pytest.mark.django_db


def survey_fields(**overrides):
    fields = {
        "round": SurveyRound.BASELINE,
        "conducted_on": dt.date(2026, 3, 10),
        "monthly_income": Decimal("2750.50"),
        "monthly_savings": Decimal("400.00"),
        "asset_value": Decimal("15000.00"),
        "food_secure": True,
        "children_in_school": False,
    }
    return fields | overrides


def test_record_outcome_survey_saves_every_value(programme):
    household = HouseholdFactory(programme=programme)

    survey = record_outcome_survey(household=household, **survey_fields())

    survey.refresh_from_db()
    assert survey.household == household
    assert survey.round == SurveyRound.BASELINE
    assert survey.conducted_on == dt.date(2026, 3, 10)
    assert survey.monthly_income == Decimal("2750.50")
    assert survey.monthly_savings == Decimal("400.00")
    assert survey.asset_value == Decimal("15000.00")
    assert survey.food_secure is True
    assert survey.children_in_school is False


def test_record_outcome_survey_accepts_household_without_school_age_children(programme):
    household = HouseholdFactory(programme=programme)

    survey = record_outcome_survey(household=household, **survey_fields(children_in_school=None))

    survey.refresh_from_db()
    assert survey.children_in_school is None


def test_record_outcome_survey_accepts_today_in_the_programme_time_zone(programme):
    household = HouseholdFactory(programme=programme)
    today = timezone.localdate(timezone=ZoneInfo(programme.timezone))

    survey = record_outcome_survey(household=household, **survey_fields(conducted_on=today))

    assert survey.conducted_on == today


def test_record_outcome_survey_refuses_a_future_date(programme):
    household = HouseholdFactory(programme=programme)
    tomorrow = timezone.localdate(timezone=ZoneInfo(programme.timezone)) + dt.timedelta(days=1)

    with pytest.raises(ValidationError) as exc:
        record_outcome_survey(household=household, **survey_fields(conducted_on=tomorrow))

    assert "conducted_on" in exc.value.message_dict
    assert not OutcomeSurvey.objects.exists()


def test_record_outcome_survey_refuses_a_second_survey_of_the_same_round(programme):
    existing = OutcomeSurveyFactory(
        household=HouseholdFactory(programme=programme), round=SurveyRound.MIDLINE
    )

    with pytest.raises(ValidationError) as exc:
        record_outcome_survey(
            household=existing.household, **survey_fields(round=SurveyRound.MIDLINE)
        )

    assert "round" in exc.value.message_dict
    assert OutcomeSurvey.objects.count() == 1


def test_record_outcome_survey_allows_the_next_round(programme):
    existing = OutcomeSurveyFactory(household=HouseholdFactory(programme=programme))

    record_outcome_survey(household=existing.household, **survey_fields(round=SurveyRound.MIDLINE))

    assert existing.household.outcome_surveys.count() == 2


@pytest.mark.parametrize("field", ["monthly_income", "monthly_savings", "asset_value"])
def test_record_outcome_survey_refuses_a_negative_amount(programme, field):
    household = HouseholdFactory(programme=programme)

    with pytest.raises(ValidationError) as exc:
        record_outcome_survey(household=household, **survey_fields(**{field: Decimal("-1.00")}))

    assert field in exc.value.message_dict
    assert not OutcomeSurvey.objects.exists()


def test_record_outcome_survey_reports_every_problem_at_once(programme):
    existing = OutcomeSurveyFactory(household=HouseholdFactory(programme=programme))
    tomorrow = timezone.localdate(timezone=ZoneInfo(programme.timezone)) + dt.timedelta(days=1)

    with pytest.raises(ValidationError) as exc:
        record_outcome_survey(household=existing.household, **survey_fields(conducted_on=tomorrow))

    assert {"conducted_on", "round"} <= set(exc.value.message_dict)


def test_record_outcome_survey_logs_codes_but_no_personal_data(programme, caplog):
    participant = ParticipantFactory(
        household=HouseholdFactory(programme=programme), first_name="Wanjiru", last_name="Okafor"
    )

    with caplog.at_level(logging.INFO, logger="apps.monitoring.services"):
        record_outcome_survey(household=participant.household, **survey_fields())

    assert participant.household.code in caplog.text
    assert "baseline" in caplog.text
    assert "Wanjiru" not in caplog.text
    assert "Okafor" not in caplog.text
