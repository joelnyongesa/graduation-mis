"""factory_boy factories for monitoring models. Synthetic data only."""

import datetime as dt
from decimal import Decimal

from factory.declarations import SubFactory
from factory.django import DjangoModelFactory

from apps.monitoring.models import GraduationCriterion, Metric, Operator, OutcomeSurvey, SurveyRound
from tests.factories import HouseholdFactory, ProgrammeFactory


class OutcomeSurveyFactory(DjangoModelFactory[OutcomeSurvey]):
    """A baseline survey. Bypasses record_outcome_survey: use it for test setup."""

    class Meta:
        model = OutcomeSurvey

    household = SubFactory(HouseholdFactory)
    round = SurveyRound.BASELINE
    conducted_on = dt.date(2026, 2, 1)
    monthly_income = Decimal("2500.00")
    monthly_savings = Decimal("300.00")
    asset_value = Decimal("12000.00")
    food_secure = False
    children_in_school = True


class GraduationCriterionFactory(DjangoModelFactory[GraduationCriterion]):
    """A numeric criterion: monthly income at least 3000."""

    class Meta:
        model = GraduationCriterion

    programme = SubFactory(ProgrammeFactory)
    metric = Metric.MONTHLY_INCOME
    operator = Operator.GTE
    value = Decimal("3000.00")
    is_active = True
