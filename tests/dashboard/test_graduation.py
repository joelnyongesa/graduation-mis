"""Graduation page (wireframes 10, M11): criteria, per-household results and bulk graduation."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Role
from apps.monitoring.graduation import evaluate_household
from apps.monitoring.models import GraduationRecord, Metric, Operator, SurveyRound
from apps.monitoring.selectors import cohort_evaluations_for_user
from apps.participants.models import ParticipantStatus
from tests.factories import CohortFactory, HouseholdFactory, ParticipantFactory, UserFactory
from tests.monitoring.factories import GraduationCriterionFactory, OutcomeSurveyFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def household_in(cohort, income, *, survey_round=SurveyRound.ENDLINE):
    household = HouseholdFactory(programme=cohort.programme)
    ParticipantFactory(household=household, cohort=cohort)
    OutcomeSurveyFactory(household=household, round=survey_round, monthly_income=Decimal(income))
    return household


@pytest.fixture
def grad(world):
    programme = world.programme
    cohort = CohortFactory(programme=programme, name="2024-B", start_date=dt.date(2024, 8, 1))
    GraduationCriterionFactory(
        programme=programme, metric=Metric.MONTHLY_INCOME, operator=Operator.GTE, value=6000
    )
    meets = household_in(cohort, 7000)
    fails = household_in(cohort, 1000)
    done = household_in(cohort, 9000)
    GraduationRecord.objects.create(
        household=done, triggered_by=UserFactory(), graduated_at=timezone.now(), result={}
    )
    done.participants.update(status=ParticipantStatus.GRADUATED)
    return world, cohort, meets, fails, done


def url(world, **query):
    base = reverse("dashboard:graduation", args=[world.programme.code])
    if query:
        base += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return base


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_graduate_household_cannot_open_the_page(grad, role):
    world = grad[0]

    assert world.client(role).get(url(world)).status_code == 403


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_graduate_household_cannot_graduate(grad, role):
    world, _, meets, _, _ = grad

    response = world.client(role).post(url(world), {"household": str(meets.pk)})

    assert response.status_code == 403
    assert not GraduationRecord.objects.filter(household=meets).exists()


def test_page_shows_criteria_counts_and_results(grad):
    world, cohort, meets, fails, done = grad

    body = world.client(ME).get(url(world, cohort=cohort.pk)).content.decode()

    assert "Active criteria" in body
    assert "monthly_income · gte" in body
    assert f"Income ≥ {world.programme.currency} 6,000" in body
    assert "3 households · 2 meet all criteria" in body
    for household in (meets, fails, done):
        assert household.code in body
    assert "Meets all" in body and "1 not met" in body and "Graduated" in body


def test_only_eligible_households_not_yet_graduated_can_be_selected(grad):
    world, cohort, meets, fails, done = grad

    body = world.client(ME).get(url(world, cohort=cohort.pk)).content.decode()

    assert f'value="{meets.pk}"' in body
    assert f'value="{fails.pk}"' not in body
    assert f'value="{done.pk}"' not in body


def test_default_cohort_is_the_newest_with_an_endline(grad):
    world, cohort, *_ = grad
    newer = CohortFactory(programme=world.programme, name="2026-A", start_date=dt.date(2026, 4, 1))
    household_in(newer, 500, survey_round=SurveyRound.MIDLINE)
    CohortFactory(programme=world.programme, name="2027-A", start_date=dt.date(2027, 1, 1))

    body = world.client(ME).get(url(world)).content.decode()

    assert f'value="{cohort.pk}" selected' in body
    assert "2024-B (endline done)" in body
    assert "2026-A (midline)" in body
    assert "2027-A (no surveys yet)" in body


def test_y_n_cells_match_the_graduation_engine(grad):
    world, cohort, *_ = grad

    evaluations = cohort_evaluations_for_user(world.users[ME], world.programme, cohort)

    assert len(evaluations) == 3
    for evaluation in evaluations:
        assert evaluation.result == evaluate_household(evaluation.household)


def test_meets_filter_hides_households_that_fail(grad):
    world, cohort, meets, fails, done = grad

    body = world.client(ME).get(url(world, cohort=cohort.pk, meets=1)).content.decode()

    assert meets.code in body and done.code in body
    assert fails.code not in body


def test_bulk_graduation_graduates_the_eligible_and_counts_refusals(grad):
    world, cohort, meets, fails, done = grad

    response = world.client(ADMIN).post(
        url(world),
        {
            "cohort": str(cohort.pk),
            "household": [str(meets.pk), str(meets.pk), str(fails.pk), str(done.pk), "junk"],
        },
    )

    assert response.status_code == 302
    assert "done=1" in response["Location"] and "refused=3" in response["Location"]
    record = GraduationRecord.objects.get(household=meets)
    assert record.triggered_by == world.users[ADMIN]
    assert not GraduationRecord.objects.filter(household=fails).exists()
    page = world.client(ADMIN).get(response["Location"]).content.decode()
    assert "1 household graduated. Status updated and audit-logged." in page


def test_households_of_another_programme_are_refused(grad):
    world, cohort, *_ = grad
    from tests.factories import ProgrammeFactory

    foreign = household_in(CohortFactory(programme=ProgrammeFactory()), 9000)

    response = world.client(ADMIN).post(url(world), {"household": str(foreign.pk)})

    assert "refused=1" in response["Location"]
    assert not GraduationRecord.objects.filter(household=foreign).exists()


def test_unknown_cohort_is_404(grad):
    world = grad[0]

    response = world.client(ME).get(url(world, cohort="00000000-0000-0000-0000-000000000000"))

    assert response.status_code == 404


def test_results_cost_a_fixed_number_of_queries(grad, django_assert_max_num_queries):
    world, cohort, *_ = grad
    for i in range(8):
        household_in(cohort, 5000 + i * 1000)
    client = world.client(ME)

    with django_assert_max_num_queries(25):
        response = client.get(url(world, cohort=cohort.pk))

    assert response.status_code == 200


def test_phone_layout_has_cards_and_cohort_eyebrow(grad):
    world, cohort, meets, *_ = grad

    body = world.client(ME).get(url(world, cohort=cohort.pk)).content.decode()

    assert "Cohort 2024-B · endline done" in body
    assert "grad-dots" in body
    assert "Bars show each criterion in order" in body
