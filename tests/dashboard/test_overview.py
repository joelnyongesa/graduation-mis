"""Overview (wireframe 03, M03) and Government Viewer aggregates (12, M13)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Role
from apps.dashboard.selectors import aggregates_for_user, overview_for_user
from apps.integrations.kobo.models import RawSubmission, SubmissionStatus
from apps.livelihoods.models import BusinessStatus
from apps.monitoring.models import GraduationRecord, SurveyRound
from apps.participants.models import ParticipantStatus
from tests.dashboard.conftest import build_side
from tests.factories import CohortFactory, HouseholdFactory, ParticipantFactory
from tests.livelihoods.factories import DisbursementFactory
from tests.monitoring.factories import OutcomeSurveyFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world, query=""):
    return reverse(f"dashboard:{name}", args=[world.programme.code]) + query


def today(programme):
    return timezone.localdate(timezone=__import__("zoneinfo").ZoneInfo(programme.timezone))


# --- routing


def test_overview_shows_the_designed_sections(world):
    body = world.client(ME).get(url("overview", world)).content.decode()

    for text in [
        "Participants enrolled",
        "Active businesses",
        "BSG savings total",
        "Seed capital disbursed",
        "Graduation rate per cohort",
        "Seed capital disbursed by month",
        "Needs attention",
        "Cohorts",
    ]:
        assert text in body
    assert world.programme.currency in body
    assert "/static/css/pages/overview.css" in body


def test_field_mentors_are_sent_to_their_home_page(world):
    response = world.client(MENTOR).get(url("overview", world))

    assert response["Location"] == url("mentor-home", world)


def test_government_viewers_get_the_aggregates_page(world):
    response = world.client(VIEWER).get(url("overview", world))

    assert response["Location"] == url("aggregates", world)


def test_export_button_shows_only_with_csv_rights(world):
    body = world.client(ADMIN).get(url("overview", world)).content.decode()

    assert url("export-overview", world) in body


# --- figures


def test_kpis_count_the_programme(world):
    data = overview_for_user(world.users[ME], world.programme)

    assert data.participants.value == 2
    assert data.active_businesses.value == 2
    assert data.disbursed_total == Decimal("30000.00")
    assert data.tranches == 2
    assert data.households == 2


def test_cohort_filter_narrows_every_figure(world):
    cohort = CohortFactory(programme=world.programme, name="Z-cohort")
    ParticipantFactory(household__programme=world.programme, cohort=cohort)
    client = world.client(ME)

    body = client.get(url("overview", world, f"?cohort={cohort.pk}")).content.decode()
    data = overview_for_user(world.users[ME], world.programme, cohort=cohort)

    assert data.participants.value == 1
    assert data.selected_cohort == cohort
    assert f'href="?cohort={cohort.pk}" class="on"' in body


def test_unknown_cohort_filter_is_ignored(world):
    response = world.client(ME).get(url("overview", world, "?cohort=not-a-uuid"))

    assert response.status_code == 200


def test_graduation_rate_counts_evaluated_cohorts_only(world):
    participant = world.a.participant
    participant.status = ParticipantStatus.GRADUATED
    participant.save()
    OutcomeSurveyFactory(household=participant.household, round=SurveyRound.ENDLINE)
    GraduationRecord.objects.create(
        household=participant.household,
        triggered_by=world.users[ME],
        graduated_at=timezone.now(),
        result={},
    )

    data = overview_for_user(world.users[ME], world.programme)

    evaluated = [c for c in data.cohorts if c.evaluated]
    assert evaluated and all(c.rate == Decimal("100.0") for c in evaluated)
    assert any(b.value == "100%" for b in data.grad_bars)


def test_unevaluated_cohorts_show_n_a(world):
    data = overview_for_user(world.users[ME], world.programme)

    assert all(b.value == "n/a" for b in data.grad_bars)
    assert data.rate is None
    assert str(data.rate_note) == "Not evaluated yet"


def test_month_chart_shows_the_last_six_months(world):
    DisbursementFactory(
        business=world.a.business,
        tranche_number=2,
        amount=Decimal("15000.00"),
        disbursed_on=today(world.programme),
    )

    data = overview_for_user(world.users[ME], world.programme)

    assert len(data.month_bars) == 6
    assert data.month_bars[-1].value == "15"


# --- needs attention


def test_struggling_businesses_need_attention(world):
    world.a.business.status = BusinessStatus.STRUGGLING
    world.a.business.save()

    body = world.client(ME).get(url("overview", world)).content.decode()

    assert "1 businesses marked struggling" in body
    assert "No mentor visit in 30 days for 1 of them" in body


def _rejected(programme):
    from apps.integrations.kobo.models import Target
    from tests.integrations.kobo.conftest import make_form

    form = make_form(programme, Target.OUTCOME_SURVEY)
    return RawSubmission.objects.create(
        source="kobo",
        form_slug=form.mapping.form_slug,
        mapping=form.mapping,
        submission_uuid="r-1",
        payload={},
        status=SubmissionStatus.REJECTED,
    )


def test_rejected_submissions_need_attention_for_programme_admins(world):
    _rejected(world.programme)

    admin = world.client(ADMIN).get(url("overview", world)).content.decode()
    me = world.client(ME).get(url("overview", world)).content.decode()

    assert "1 rejected Kobo submissions" in admin
    assert "rejected Kobo submissions" not in me


def test_missing_surveys_of_a_running_cohort_need_attention(world):
    now = today(world.programme)
    cohort = CohortFactory(
        programme=world.programme,
        name="Running",
        start_date=now - dt.timedelta(days=60),
        end_date=now + dt.timedelta(days=600),
    )
    ParticipantFactory(household=HouseholdFactory(programme=world.programme), cohort=cohort)

    body = world.client(ME).get(url("overview", world)).content.decode()

    assert "1 households missing baseline survey" in body
    assert "Cohort Running" in body


def test_nothing_to_do_says_so(world):
    # Dates relative to today, so only the baseline is due whatever day the test runs on
    # (fixed dates made the midline fall due on later days).
    now = today(world.programme)
    for side in (world.a, world.b):
        cohort = side.participant.cohort
        cohort.start_date = now - dt.timedelta(days=60)
        cohort.end_date = now + dt.timedelta(days=600)
        cohort.save()
    # Their baseline is due: record it.
    OutcomeSurveyFactory(household=world.a.household)
    OutcomeSurveyFactory(household=world.b.household)

    body = world.client(ME).get(url("overview", world)).content.decode()

    assert "Nothing needs attention right now." in body


# --- aggregates


def test_government_viewer_sees_suppressed_aggregates(world):
    # A name Faker never generates: a random one can equal the signed-in viewer's own name,
    # which the page header shows.
    world.a.participant.first_name = "Unmistakable-Participant-Name"
    world.a.participant.save()

    body = world.client(VIEWER).get(url("aggregates", world)).content.decode()

    assert "You are viewing aggregate figures only." in body
    assert "&lt;5" in body
    assert "Unmistakable-Participant-Name" not in body


def test_government_viewer_money_is_hidden_for_a_tiny_scope(world):
    data = aggregates_for_user(world.users[VIEWER], world.programme)

    assert data.savings_total is None
    assert data.participants.value is None


def test_aggregate_rows_show_numbers_once_groups_are_large(world):
    area = world.a.household.area
    for _ in range(6):
        ParticipantFactory(household=HouseholdFactory(programme=world.programme, area=area))
    for _ in range(5):
        build_side(world.programme, "11112222")

    data = aggregates_for_user(world.users[VIEWER], world.programme, group="cohort")

    big = [r for r in data.rows if r.enrolled.value is not None]
    assert data.group == "cohort"
    assert all(r.enrolled.value >= 5 for r in big)
    assert all(r.graduated.value is None or r.graduated.value == 0 for r in big)


def test_graduate_count_hidden_when_its_complement_is_small(world):
    cohort = CohortFactory(programme=world.programme, name="Big")
    people = [
        ParticipantFactory(household__programme=world.programme, cohort=cohort) for _ in range(8)
    ]
    for p in people[:6]:
        p.status = ParticipantStatus.GRADUATED
        p.save()

    data = aggregates_for_user(world.users[VIEWER], world.programme, group="cohort")

    row = next(r for r in data.rows if r.label == "Big")
    assert row.enrolled.value == 8
    assert row.graduated.value is None  # 2 did not graduate
    assert row.rate is None


def test_group_by_offers_the_programmes_own_levels(world):
    data = aggregates_for_user(world.users[ADMIN], world.programme)

    labels = [label for _value, label in data.groups]
    assert labels == [*world.programme.admin_level_names[1:3], "Cohort"]


def test_unknown_grouping_falls_back_to_the_first(world):
    data = aggregates_for_user(world.users[ADMIN], world.programme, group="drop table")

    assert data.group == "level1"


def test_aggregates_table_is_swapped_alone_for_htmx(world):
    response = world.client(VIEWER).get(
        url("aggregates", world, "?group=cohort"), HTTP_HX_REQUEST="true"
    )

    body = response.content.decode()
    assert "<html" not in body
    assert "By Cohort" in body


def test_other_roles_see_exact_aggregates(world):
    data = aggregates_for_user(world.users[ADMIN], world.programme)

    assert data.participants.value == 2
    assert not data.aggregate_only


# --- query counts


@pytest.fixture
def busy(world):
    for i in range(4):
        build_side(world.programme, f"7{i:07d}")
    return world


def test_overview_query_count_does_not_grow_with_rows(busy, django_assert_max_num_queries):
    client = busy.client(ADMIN)
    client.get(url("overview", busy))  # warm session

    with django_assert_max_num_queries(40):
        response = client.get(url("overview", busy))

    assert response.status_code == 200


def test_aggregates_query_count_does_not_grow_with_rows(busy, django_assert_max_num_queries):
    client = busy.client(VIEWER)
    client.get(url("aggregates", busy))

    with django_assert_max_num_queries(40):
        response = client.get(url("aggregates", busy))

    assert response.status_code == 200
