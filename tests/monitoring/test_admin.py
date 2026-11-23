"""Monitoring admin screens."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.models import User
from apps.monitoring.models import GraduationCriterion, Metric, Operator
from tests.factories import HouseholdFactory
from tests.monitoring.factories import GraduationCriterionFactory, OutcomeSurveyFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client_logged_in(client):
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    return client


def make_rows(programme, count=5):
    for _ in range(count):
        OutcomeSurveyFactory(household=HouseholdFactory(programme=programme))
        GraduationCriterionFactory(programme=programme)


@pytest.mark.parametrize("model", ["outcomesurvey", "graduationcriterion"])
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client_logged_in, programme, django_assert_max_num_queries, model
):
    make_rows(programme)

    with django_assert_max_num_queries(12):
        response = admin_client_logged_in.get(reverse(f"admin:monitoring_{model}_changelist"))

    assert response.status_code == 200


def test_outcome_surveys_cannot_be_added_in_the_admin(admin_client_logged_in):
    response = admin_client_logged_in.get(reverse("admin:monitoring_outcomesurvey_add"))

    assert response.status_code == 403


def test_outcome_survey_admin_is_view_only(admin_client_logged_in):
    survey = OutcomeSurveyFactory(monthly_income=Decimal("2500.00"))
    url = reverse("admin:monitoring_outcomesurvey_change", args=[survey.pk])

    page = admin_client_logged_in.get(url)
    response = admin_client_logged_in.post(url, {"monthly_income": "99999.00"})

    assert page.status_code == 200
    assert response.status_code == 403
    survey.refresh_from_db()
    assert survey.monthly_income == Decimal("2500.00")


def test_outcome_survey_search_matches_household_code(admin_client_logged_in):
    survey = OutcomeSurveyFactory()
    OutcomeSurveyFactory()

    response = admin_client_logged_in.get(
        reverse("admin:monitoring_outcomesurvey_changelist"), {"q": survey.household.code}
    )

    assert "1 result" in response.content.decode()


def test_graduation_criterion_can_be_added_in_the_admin(admin_client_logged_in, programme):
    response = admin_client_logged_in.post(
        reverse("admin:monitoring_graduationcriterion_add"),
        {
            "programme": programme.pk,
            "metric": Metric.FOOD_SECURE,
            "operator": Operator.IS_TRUE,
            "value": "",
            "is_active": "on",
        },
    )

    assert response.status_code == 302
    assert programme.graduation_criteria.filter(metric=Metric.FOOD_SECURE).exists()


def test_graduation_criterion_admin_shows_error_for_incompatible_operator(
    admin_client_logged_in, programme
):
    response = admin_client_logged_in.post(
        reverse("admin:monitoring_graduationcriterion_add"),
        {
            "programme": programme.pk,
            "metric": Metric.MONTHLY_INCOME,
            "operator": Operator.IS_TRUE,
            "value": "",
            "is_active": "on",
        },
    )

    assert response.status_code == 200  # form redisplayed, nothing saved
    assert "A number metric must use" in response.content.decode()
    assert not GraduationCriterion.objects.exists()


def test_graduation_criterion_admin_shows_error_for_missing_value(admin_client_logged_in):
    criterion = GraduationCriterionFactory()

    response = admin_client_logged_in.post(
        reverse("admin:monitoring_graduationcriterion_change", args=[criterion.pk]),
        {
            "programme": criterion.programme.pk,
            "metric": Metric.ASSET_VALUE,
            "operator": Operator.GTE,
            "value": "",
            "is_active": "on",
        },
    )

    assert response.status_code == 200
    assert "Give a value to compare with." in response.content.decode()
    criterion.refresh_from_db()
    assert criterion.metric == Metric.MONTHLY_INCOME
