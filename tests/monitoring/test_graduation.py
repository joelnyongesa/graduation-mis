"""The graduation engine (SPEC.md §6.4, §11.4; ADR 0012)."""

import datetime as dt
from decimal import Decimal

import pytest
from auditlog.models import LogEntry
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.core.models import Role, User
from apps.livelihoods.models import BusinessStatus
from apps.monitoring.graduation import (
    CriterionStatus,
    evaluate_household,
    graduate_household,
)
from apps.monitoring.models import GraduationRecord, Metric, Operator, SurveyRound
from apps.participants.models import ParticipantStatus
from tests.factories import HouseholdFactory, ParticipantFactory, ProgrammeMembershipFactory
from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    SavingsGroupFactory,
    SavingsGroupMembershipFactory,
)
from tests.monitoring.factories import GraduationCriterionFactory, OutcomeSurveyFactory

D = Decimal


@pytest.fixture
def household(programme):
    household = HouseholdFactory(programme=programme)
    ParticipantFactory(household=household)
    return household


def criterion(household, metric, operator=Operator.IS_TRUE, value=None, **kwargs):
    return GraduationCriterionFactory(
        programme=household.programme, metric=metric, operator=operator, value=value, **kwargs
    )


def survey(household, round=SurveyRound.BASELINE, **fields):
    return OutcomeSurveyFactory(household=household, round=round, **fields)


def give_business(household, status=BusinessStatus.ACTIVE):
    business = BusinessFactory(programme=household.programme, status=status)
    BusinessOwnerFactory(business=business, participant=household.participants.first())
    return business


def give_membership(household, left_on=None):
    group = SavingsGroupFactory(programme=household.programme)
    return SavingsGroupMembershipFactory(
        group=group,
        participant=household.participants.first(),
        joined_on=dt.date(2026, 2, 1),
        left_on=left_on,
    )


def only_result(household):
    result = evaluate_household(household)
    assert len(result.criteria) == 1
    return result.criteria[0]


# --- numeric metrics and operators -------------------------------------------------------------

NUMERIC = [Metric.MONTHLY_INCOME, Metric.MONTHLY_SAVINGS, Metric.ASSET_VALUE]


@pytest.mark.parametrize("metric", NUMERIC)
@pytest.mark.parametrize(
    ("operator", "observed", "status"),
    [
        (Operator.GTE, "999.99", CriterionStatus.FAIL),
        (Operator.GTE, "1000.00", CriterionStatus.PASS),  # exactly at the threshold
        (Operator.GTE, "1000.01", CriterionStatus.PASS),
        (Operator.LTE, "999.99", CriterionStatus.PASS),
        (Operator.LTE, "1000.00", CriterionStatus.PASS),
        (Operator.LTE, "1000.01", CriterionStatus.FAIL),
        (Operator.EQ, "1000.00", CriterionStatus.PASS),
        (Operator.EQ, "1000.01", CriterionStatus.FAIL),
    ],
)
def test_numeric_metric_compared_with_threshold(household, metric, operator, observed, status):
    criterion(household, metric, operator, D("1000.00"))
    survey(household, **{metric.value: D(observed)})
    result = only_result(household)
    assert result.status == status
    assert result.observed == D(observed)


@pytest.mark.parametrize("metric", NUMERIC + [Metric.FOOD_SECURE, Metric.CHILDREN_IN_SCHOOL])
def test_survey_metric_without_any_survey_is_missing_and_fails(household, metric):
    if metric in NUMERIC:
        criterion(household, metric, Operator.GTE, D("1"))
    else:
        criterion(household, metric)
    result = evaluate_household(household)
    assert result.criteria[0].status == CriterionStatus.MISSING
    assert result.eligible is False
    assert result.survey_round is None


# --- yes/no metrics ----------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "status"), [(True, "pass"), (False, "fail")])
def test_food_secure_must_be_true(household, value, status):
    criterion(household, Metric.FOOD_SECURE)
    survey(household, food_secure=value)
    assert only_result(household).status == status


@pytest.mark.parametrize(
    ("value", "status"), [(True, "pass"), (False, "fail"), (None, "not_applicable")]
)
def test_children_in_school_empty_means_not_applicable_and_passes(household, value, status):
    criterion(household, Metric.CHILDREN_IN_SCHOOL)
    survey(household, children_in_school=value)
    result = only_result(household)
    assert result.status == status
    assert result.passed is (status != "fail")


@pytest.mark.parametrize(
    ("business_status", "passes"),
    [
        (BusinessStatus.ACTIVE, True),
        (BusinessStatus.STRUGGLING, False),
        (BusinessStatus.CLOSED, False),
    ],
)
def test_only_an_active_business_counts(household, business_status, passes):
    criterion(household, Metric.HAS_ACTIVE_BUSINESS)
    give_business(household, business_status)
    assert only_result(household).passed is passes


def test_household_without_business_fails_has_active_business(household):
    criterion(household, Metric.HAS_ACTIVE_BUSINESS)
    assert only_result(household).status == CriterionStatus.FAIL


@pytest.mark.parametrize(("left_on", "passes"), [(None, True), (dt.date(2026, 3, 1), False)])
def test_only_an_open_savings_group_membership_counts(household, left_on, passes):
    criterion(household, Metric.IS_SAVINGS_GROUP_MEMBER)
    give_membership(household, left_on)
    assert only_result(household).passed is passes


def test_household_without_savings_group_fails_membership_metric(household):
    criterion(household, Metric.IS_SAVINGS_GROUP_MEMBER)
    assert only_result(household).status == CriterionStatus.FAIL


# --- which survey, which criteria --------------------------------------------------------------


def test_latest_round_is_used_even_if_entered_with_an_earlier_date(household):
    criterion(household, Metric.MONTHLY_INCOME, Operator.GTE, D("3000"))
    survey(
        household, SurveyRound.ENDLINE, conducted_on=dt.date(2026, 1, 1), monthly_income=D("5000")
    )
    survey(
        household, SurveyRound.MIDLINE, conducted_on=dt.date(2026, 6, 1), monthly_income=D("100")
    )
    survey(
        household, SurveyRound.BASELINE, conducted_on=dt.date(2026, 9, 1), monthly_income=D("50")
    )
    result = evaluate_household(household)
    assert result.survey_round == SurveyRound.ENDLINE
    assert result.criteria[0].observed == D("5000")


def test_inactive_criteria_are_ignored(household):
    criterion(household, Metric.FOOD_SECURE)
    criterion(household, Metric.HAS_ACTIVE_BUSINESS, is_active=False)
    survey(household, food_secure=True)
    result = evaluate_household(household)
    assert [c.metric for c in result.criteria] == [Metric.FOOD_SECURE]
    assert result.eligible is True


def test_no_active_criteria_means_nobody_is_eligible(household):
    survey(household, food_secure=True)
    result = evaluate_household(household)
    assert result.criteria == ()
    assert result.eligible is False


def test_criteria_of_another_programme_are_ignored(household):
    GraduationCriterionFactory(metric=Metric.FOOD_SECURE, operator=Operator.IS_TRUE, value=None)
    assert evaluate_household(household).criteria == ()


def test_one_failing_criterion_makes_the_household_ineligible(household):
    criterion(household, Metric.FOOD_SECURE)
    criterion(household, Metric.HAS_ACTIVE_BUSINESS)
    survey(household, food_secure=True)
    assert evaluate_household(household).eligible is False


def test_evaluation_writes_nothing(household, django_assert_max_num_queries):
    criterion(household, Metric.FOOD_SECURE)
    survey(household, food_secure=True)
    logs_before = LogEntry.objects.count()
    with django_assert_max_num_queries(4):  # surveys, business, savings group, criteria
        evaluate_household(household)
    assert LogEntry.objects.count() == logs_before
    assert not GraduationRecord.objects.exists()


# --- the worked example in docs/GRADUATION.md ---------------------------------------------------


def documented_example(programme):
    """Exactly the household and criteria of docs/GRADUATION.md."""
    household = HouseholdFactory(programme=programme)
    ParticipantFactory(household=household)
    for metric, operator, value in [
        (Metric.MONTHLY_INCOME, Operator.GTE, D("3000.00")),
        (Metric.MONTHLY_SAVINGS, Operator.GTE, D("500.00")),
        (Metric.ASSET_VALUE, Operator.GTE, D("15000.00")),
        (Metric.FOOD_SECURE, Operator.IS_TRUE, None),
        (Metric.CHILDREN_IN_SCHOOL, Operator.IS_TRUE, None),
        (Metric.HAS_ACTIVE_BUSINESS, Operator.IS_TRUE, None),
        (Metric.IS_SAVINGS_GROUP_MEMBER, Operator.IS_TRUE, None),
    ]:
        criterion(household, metric, operator, value)
    survey(
        household,
        SurveyRound.BASELINE,
        conducted_on=dt.date(2025, 2, 10),
        monthly_income=D("1200.00"),
        monthly_savings=D("0.00"),
        asset_value=D("5000.00"),
        food_secure=False,
        children_in_school=True,
    )
    survey(
        household,
        SurveyRound.MIDLINE,
        conducted_on=dt.date(2025, 11, 10),
        monthly_income=D("3000.00"),
        monthly_savings=D("450.00"),
        asset_value=D("18000.00"),
        food_secure=True,
        children_in_school=None,
    )
    give_business(household)
    give_membership(household)
    return household


def test_documented_graduation_example_matches_docs(programme):
    household = documented_example(programme)
    result = evaluate_household(household)
    table = [(c.metric.value, c.observed, c.status.value) for c in result.criteria]
    assert result.survey_round == SurveyRound.MIDLINE
    assert table == [
        ("asset_value", D("18000.00"), "pass"),
        ("children_in_school", None, "not_applicable"),
        ("food_secure", True, "pass"),
        ("has_active_business", True, "pass"),
        ("is_savings_group_member", True, "pass"),
        ("monthly_income", D("3000.00"), "pass"),
        ("monthly_savings", D("450.00"), "fail"),
    ]
    assert result.eligible is False

    # The endline survey in the docs raises savings to 600.00, and the household qualifies.
    survey(
        household,
        SurveyRound.ENDLINE,
        conducted_on=dt.date(2026, 7, 10),
        monthly_income=D("3400.00"),
        monthly_savings=D("600.00"),
        asset_value=D("21000.00"),
        food_secure=True,
        children_in_school=None,
    )
    assert evaluate_household(household).eligible is True


# --- graduate_household ------------------------------------------------------------------------


@pytest.fixture
def eligible(household):
    criterion(household, Metric.FOOD_SECURE)
    survey(household, food_secure=True)
    return household


def staff(household, role=Role.ME_OFFICER):
    return ProgrammeMembershipFactory(programme=household.programme, role=role).user


def test_graduating_sets_participants_graduated_and_records_who_and_why(eligible):
    user = staff(eligible)
    record = graduate_household(household=eligible, triggered_by=user)
    assert record.triggered_by == user
    assert record.result["eligible"] is True
    assert record.result["criteria"] == [
        {
            "metric": "food_secure",
            "operator": "is_true",
            "threshold": None,
            "observed": True,
            "status": "pass",
        }
    ]
    assert {p.status for p in eligible.participants.all()} == {ParticipantStatus.GRADUATED}


def test_graduation_snapshot_stores_money_as_text(household):
    criterion(household, Metric.MONTHLY_INCOME, Operator.GTE, D("3000.00"))
    survey(household, monthly_income=D("3500.50"))
    record = graduate_household(household=household, triggered_by=staff(household))
    assert record.result["criteria"][0]["observed"] == "3500.50"
    assert record.result["criteria"][0]["threshold"] == "3000.00"


def test_graduation_status_change_is_audit_logged_with_the_user_as_actor(eligible):
    user = staff(eligible)
    graduate_household(household=eligible, triggered_by=user)
    participant = eligible.participants.get()
    entry = (
        LogEntry.objects.get_for_object(participant)
        .filter(action=LogEntry.Action.UPDATE)
        .latest("timestamp")
    )
    assert entry.changes_dict["status"] == ["enrolled", "graduated"]
    assert entry.actor == user


def test_household_that_is_not_eligible_cannot_graduate(household):
    criterion(household, Metric.FOOD_SECURE)
    survey(household, food_secure=False)
    with pytest.raises(ValidationError):
        graduate_household(household=household, triggered_by=staff(household))
    assert not GraduationRecord.objects.exists()
    assert household.participants.get().status == ParticipantStatus.ENROLLED


def test_household_cannot_graduate_twice(eligible):
    user = staff(eligible)
    graduate_household(household=eligible, triggered_by=user)
    with pytest.raises(ValidationError):
        graduate_household(household=eligible, triggered_by=user)
    assert GraduationRecord.objects.count() == 1


def test_exited_participant_stays_exited(eligible):
    ParticipantFactory(
        household=eligible, status=ParticipantStatus.EXITED, exit_reason="moved_away"
    )
    graduate_household(household=eligible, triggered_by=staff(eligible))
    statuses = sorted(p.status for p in eligible.participants.all())
    assert statuses == [ParticipantStatus.EXITED, ParticipantStatus.GRADUATED]


def test_household_with_only_exited_participants_cannot_graduate(eligible):
    eligible.participants.update(status=ParticipantStatus.EXITED, exit_reason="moved_away")
    with pytest.raises(ValidationError):
        graduate_household(household=eligible, triggered_by=staff(eligible))


@pytest.mark.parametrize("role", [Role.FIELD_MENTOR, Role.GOVERNMENT_VIEWER])
def test_field_mentor_and_government_viewer_cannot_graduate_a_household(eligible, role):
    with pytest.raises(PermissionDenied):
        graduate_household(household=eligible, triggered_by=staff(eligible, role))
    assert not GraduationRecord.objects.exists()


def test_programme_admin_can_graduate_a_household(eligible):
    graduate_household(household=eligible, triggered_by=staff(eligible, Role.PROGRAMME_ADMIN))
    assert GraduationRecord.objects.filter(household=eligible).exists()


def test_graduation_log_has_code_not_names(eligible, caplog):
    participant = eligible.participants.get()
    with caplog.at_level("INFO", logger="apps.monitoring"):
        graduate_household(household=eligible, triggered_by=staff(eligible))
    assert eligible.code in caplog.text
    assert participant.first_name not in caplog.text


@pytest.mark.django_db
def test_graduation_record_admin_is_read_only(client, eligible):
    graduate_household(household=eligible, triggered_by=staff(eligible))
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    assert client.get(reverse("admin:monitoring_graduationrecord_changelist")).status_code == 200
    assert client.get(reverse("admin:monitoring_graduationrecord_add")).status_code == 403
