"""Monitoring models: database constraints and clean() rules (SPEC.md §6.4, §11.1)."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.monitoring.models import (
    BOOLEAN_METRICS,
    NUMERIC_METRICS,
    Metric,
    Operator,
    SurveyRound,
)
from tests.factories import HouseholdFactory, ProgrammeFactory
from tests.monitoring.factories import GraduationCriterionFactory, OutcomeSurveyFactory

pytestmark = pytest.mark.django_db


def build_criterion(**fields):
    """An unsaved criterion in a saved programme, so clean() reports only the rule under test."""
    return GraduationCriterionFactory.build(programme=ProgrammeFactory(), **fields)


def rejected_by_database(factory, **fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        factory(**fields)


def clean_errors(obj) -> dict[str, list[str]]:
    with pytest.raises(ValidationError) as exc:
        obj.full_clean()
    return exc.value.message_dict


# --- OutcomeSurvey


def test_factory_survey_is_valid():
    OutcomeSurveyFactory().full_clean()


def test_household_has_at_most_one_survey_per_round():
    survey = OutcomeSurveyFactory(round=SurveyRound.MIDLINE)
    rejected_by_database(
        OutcomeSurveyFactory, household=survey.household, round=SurveyRound.MIDLINE
    )


def test_household_can_have_one_survey_of_each_round():
    survey = OutcomeSurveyFactory(round=SurveyRound.BASELINE)
    OutcomeSurveyFactory(household=survey.household, round=SurveyRound.MIDLINE)
    OutcomeSurveyFactory(household=survey.household, round=SurveyRound.ENDLINE)

    assert survey.household.outcome_surveys.count() == 3


def test_survey_round_must_be_a_known_round():
    rejected_by_database(OutcomeSurveyFactory, round="followup")


@pytest.mark.parametrize("field", ["monthly_income", "monthly_savings", "asset_value"])
def test_survey_amounts_cannot_be_negative_in_the_database(field):
    rejected_by_database(OutcomeSurveyFactory, **{field: Decimal("-0.01")})


@pytest.mark.parametrize("field", ["monthly_income", "monthly_savings", "asset_value"])
def test_survey_clean_reports_negative_amounts_on_the_field(field):
    survey = OutcomeSurveyFactory.build(household=HouseholdFactory(), **{field: Decimal("-1.00")})

    assert field in clean_errors(survey)


def test_survey_without_school_age_children_is_valid():
    OutcomeSurveyFactory(children_in_school=None).full_clean()


def test_survey_str_shows_household_code_and_round_only():
    survey = OutcomeSurveyFactory(round=SurveyRound.ENDLINE)

    assert str(survey) == f"{survey.household.code} endline"


# --- GraduationCriterion


def test_metric_whitelist_matches_spec_md():
    assert set(Metric.values) == {
        "monthly_income",
        "monthly_savings",
        "asset_value",
        "food_secure",
        "children_in_school",
        "has_active_business",
        "is_savings_group_member",
    }


def test_every_metric_is_either_boolean_or_numeric():
    assert set(Metric) == BOOLEAN_METRICS | NUMERIC_METRICS
    assert not BOOLEAN_METRICS & NUMERIC_METRICS


@pytest.mark.parametrize("metric", sorted(NUMERIC_METRICS))
def test_factory_numeric_criterion_is_valid_for_each_numeric_metric(metric, programme):
    GraduationCriterionFactory(programme=programme, metric=metric).full_clean()


@pytest.mark.parametrize("metric", sorted(BOOLEAN_METRICS))
def test_boolean_criterion_with_is_true_and_no_value_is_valid(metric, programme):
    GraduationCriterionFactory(
        programme=programme, metric=metric, operator=Operator.IS_TRUE, value=None
    ).full_clean()


def test_criterion_metric_must_be_in_the_whitelist():
    rejected_by_database(GraduationCriterionFactory, metric="household_size")


def test_criterion_operator_must_be_known():
    rejected_by_database(GraduationCriterionFactory, operator="gt")


def test_database_rejects_is_true_with_a_value():
    rejected_by_database(
        GraduationCriterionFactory,
        metric=Metric.FOOD_SECURE,
        operator=Operator.IS_TRUE,
        value=Decimal("1"),
    )


def test_database_rejects_comparison_without_a_value():
    rejected_by_database(GraduationCriterionFactory, operator=Operator.GTE, value=None)


def test_database_rejects_numeric_metric_with_is_true():
    rejected_by_database(
        GraduationCriterionFactory,
        metric=Metric.MONTHLY_INCOME,
        operator=Operator.IS_TRUE,
        value=None,
    )


def test_database_rejects_boolean_metric_with_a_comparison():
    rejected_by_database(
        GraduationCriterionFactory,
        metric=Metric.FOOD_SECURE,
        operator=Operator.GTE,
        value=Decimal("1"),
    )


def test_database_rejects_negative_threshold():
    rejected_by_database(GraduationCriterionFactory, value=Decimal("-5.00"))


def test_clean_rejects_numeric_metric_with_is_true():
    criterion = build_criterion(operator=Operator.IS_TRUE, value=None)

    assert "operator" in clean_errors(criterion)


def test_clean_rejects_boolean_metric_with_a_comparison():
    criterion = build_criterion(
        metric=Metric.HAS_ACTIVE_BUSINESS, operator=Operator.EQ, value=Decimal("1")
    )

    assert "operator" in clean_errors(criterion)


def test_clean_rejects_is_true_with_a_value():
    criterion = build_criterion(
        metric=Metric.FOOD_SECURE, operator=Operator.IS_TRUE, value=Decimal("1")
    )

    errors = clean_errors(criterion)
    assert "value" in errors
    assert "operator" not in errors


def test_clean_rejects_comparison_without_a_value():
    criterion = build_criterion(operator=Operator.LTE, value=None)

    assert "value" in clean_errors(criterion)


def test_clean_rejects_negative_threshold():
    criterion = build_criterion(value=Decimal("-1.00"))

    assert "value" in clean_errors(criterion)


def test_clean_reports_unknown_metric_only_once():
    criterion = build_criterion(metric="household_size")

    errors = clean_errors(criterion)
    assert list(errors) == ["metric"]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"operator": Operator.GTE, "value": Decimal("3000.00")}, "monthly_income ≥ 3000.00"),
        ({"operator": Operator.LTE, "value": Decimal("10.50")}, "monthly_income ≤ 10.50"),
        ({"operator": Operator.EQ, "value": Decimal("0.00")}, "monthly_income = 0.00"),
        (
            {"metric": Metric.FOOD_SECURE, "operator": Operator.IS_TRUE, "value": None},
            "food_secure is true",
        ),
    ],
)
def test_criterion_str_reads_as_a_rule(fields, expected):
    assert str(build_criterion(**fields)) == expected
