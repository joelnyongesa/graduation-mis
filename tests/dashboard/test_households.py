"""Households list and detail pages (wireframes 04, 05, M05, M06; ADR 0016)."""

import pytest
from auditlog.models import LogEntry
from django.urls import reverse

from apps.core.models import Role
from apps.monitoring.models import OutcomeSurvey
from apps.participants.models import ConsentRecord, Participant, ParticipantIdentity
from tests.dashboard.conftest import NATIONAL_ID, build_side
from tests.factories import CohortFactory, ConsentRecordFactory, ParticipantFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world, *args):
    return reverse(f"dashboard:{name}", args=[world.programme.code, *args])


def top_area(area):
    while area.parent_id:
        area = area.parent
    return area


# --- list


def test_list_shows_every_household_in_scope(world):
    body = world.client(ME).get(url("households", world)).content.decode()

    assert world.a.household.code in body
    assert world.b.household.code in body
    assert "Showing 1–2 of 2" in body


def test_search_by_name_is_posted_so_it_never_reaches_the_url(world):
    name = world.b.participant.last_name

    response = world.client(ME).post(url("households", world), {"q": name})

    body = response.content.decode()
    assert world.b.household.code in body
    assert world.a.household.code not in body


def test_search_by_code(world):
    body = world.client(ME).post(url("households", world), {"q": world.a.household.code}).content
    assert world.b.household.code not in body.decode()


def test_status_chip_filters_by_participant_status(world):
    Participant.objects.filter(pk=world.b.participant.pk).update(status="active")

    body = world.client(ME).post(url("households", world), {"status": "active"}).content.decode()

    assert world.b.household.code in body
    assert world.a.household.code not in body


def test_cohort_and_area_filters(world):
    cohort = CohortFactory(programme=world.programme)
    ParticipantFactory(household=world.b.household, cohort=cohort)
    client = world.client(ME)

    by_cohort = client.post(url("households", world), {"cohort": str(cohort.pk)}).content.decode()
    area = top_area(world.a.household.area)
    by_area = client.post(url("households", world), {"area": str(area.pk)}).content.decode()

    assert world.b.household.code in by_cohort and world.a.household.code not in by_cohort
    assert world.a.household.code in by_area and world.b.household.code not in by_area


def test_htmx_filter_returns_only_the_results(world):
    response = world.client(ME).post(url("households", world), {"q": ""}, HTTP_HX_REQUEST="true")

    body = response.content.decode()
    assert "<html" not in body
    assert 'hx-swap-oob="true"' in body


def test_no_match_shows_the_empty_state(world):
    body = world.client(ME).post(url("households", world), {"q": "zzz-nothing"}).content.decode()
    assert "No households match these filters" in body


def test_enrol_and_export_buttons_follow_capabilities(world):
    admin = world.client(ADMIN).get(url("households", world)).content.decode()
    mentor = world.client(MENTOR).get(url("households", world)).content.decode()

    assert url("enrol", world) in admin and url("export-households", world) in admin
    assert url("enrol", world) not in mentor and url("export-households", world) not in mentor


def test_field_mentor_lists_only_households_in_assigned_areas(world):
    body = world.client(MENTOR).get(url("households", world)).content.decode()

    assert world.a.household.code in body
    assert world.b.household.code not in body


def _queries(client, target):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as ctx:
        assert client.get(target).status_code == 200
    return len(ctx.captured_queries)


def test_list_query_count_does_not_grow_with_rows(world):
    client = world.client(ME)
    target = url("households", world)
    client.get(target)  # warm the session
    few = _queries(client, target)
    for i in range(6):
        build_side(world.programme, f"7{i:07d}")

    assert _queries(client, target) == few
    assert few <= 20


# --- detail


def test_detail_shows_the_board_05_cards(world):
    body = world.client(ADMIN).get(url("household", world, world.a.household.pk)).content.decode()

    for heading in ["Participant", "Consent", "Outcome surveys", "Graduation check", "Livelihood"]:
        assert heading in body
    assert "Eligibility at targeting" in body
    assert "•••••678" in body
    assert NATIONAL_ID not in body
    assert "Exit and anonymise" in body
    assert world.a.business.name in body


def test_missing_survey_rounds_show_their_due_dates(world):
    body = world.client(ME).get(url("household", world, world.a.household.pk)).content.decode()
    cohort = world.a.participant.cohort

    assert "Not yet" in body
    assert cohort.end_date.strftime("%d %b %Y") in body


def test_field_mentor_never_sees_identity_or_exit(world):
    body = world.client(MENTOR).get(url("household", world, world.a.household.pk)).content.decode()

    # The full ID and any masked form ("•••••678"); a bare "678" can occur by chance in a UUID.
    assert NATIONAL_ID not in body
    assert "•" + NATIONAL_ID[-3:] not in body
    assert "Reveal" not in body
    assert "Exit participant" not in body


def test_field_mentor_cannot_open_households_outside_assigned_areas(world):
    response = world.client(MENTOR).get(url("household", world, world.b.household.pk))
    assert response.status_code == 404


@pytest.mark.parametrize(
    "name",
    ["households", "household", "add-survey", "consent", "reveal", "exit", "withdraw", "enrol"],
)
def test_government_viewer_is_refused_every_household_page(world, name):
    args = {
        "households": [],
        "enrol": [],
        "household": [world.a.household.pk],
        "add-survey": [world.a.household.pk],
        "consent": [world.a.household.pk],
        "reveal": [world.a.participant.pk],
        "exit": [world.a.participant.pk],
        "withdraw": [world.a.participant.pk],
    }[name]
    client = world.client(VIEWER)
    method = client.post if name == "reveal" else client.get

    assert method(url(name, world, *args)).status_code == 403


def test_detail_query_count_is_bounded(world, django_assert_max_num_queries):
    client = world.client(ADMIN)
    with django_assert_max_num_queries(40):
        assert client.get(url("household", world, world.a.household.pk)).status_code == 200


# --- reveal


def test_reveal_needs_post_and_a_reason(world):
    client = world.client(ME)
    target = url("reveal", world, world.a.participant.pk)

    assert client.get(target).status_code == 405
    assert client.post(target, {}).status_code == 400
    assert not LogEntry.objects.filter(action=LogEntry.Action.ACCESS).exists()


def test_reveal_shows_both_values_and_audits_each_with_the_reason(world):
    response = world.client(ME).post(
        url("reveal", world, world.a.participant.pk),
        {"reason": "verify_disbursement"},
        HTTP_HX_REQUEST="true",
    )

    body = response.content.decode()
    assert response.status_code == 200
    assert "<html" not in body
    assert NATIONAL_ID in body
    assert response["Cache-Control"] == "no-store"
    entries = LogEntry.objects.filter(action=LogEntry.Action.ACCESS)
    assert entries.count() == 2
    assert {e.additional_data["field"] for e in entries} == {"national_id", "phone_number"}
    assert {e.additional_data["reason"] for e in entries} == {"verify_disbursement"}
    assert "logged as audit event" in body


def test_reveal_without_javascript_returns_the_full_page(world):
    response = world.client(ADMIN).post(
        url("reveal", world, world.a.participant.pk), {"reason": "data_correction"}
    )
    assert "<html" in response.content.decode()


def test_field_mentor_cannot_reveal(world):
    response = world.client(MENTOR).post(
        url("reveal", world, world.a.participant.pk), {"reason": "data_correction"}
    )
    assert response.status_code == 403


# --- surveys and consent


def survey_data(**overrides):
    data = {
        "round": "baseline",
        "conducted_on": "2026-03-01",
        "monthly_income": "2400",
        "monthly_savings": "0",
        "asset_value": "6500",
        "food_secure": "no",
        "children_in_school": "na",
    }
    return data | overrides


def test_add_survey_saves_and_returns_to_the_household(world):
    response = world.client(ME).post(url("add-survey", world, world.a.household.pk), survey_data())

    assert response.status_code == 302
    survey = OutcomeSurvey.objects.get(household=world.a.household)
    assert survey.children_in_school is None
    assert survey.food_secure is False


def test_add_survey_shows_service_errors(world):
    client = world.client(ME)
    client.post(url("add-survey", world, world.a.household.pk), survey_data())

    response = client.post(url("add-survey", world, world.a.household.pk), survey_data())

    assert response.status_code == 200
    assert OutcomeSurvey.objects.count() == 1
    assert 'role="alert"' in response.content.decode()


def test_field_mentor_cannot_add_surveys(world):
    response = world.client(MENTOR).get(url("add-survey", world, world.a.household.pk))
    assert response.status_code == 403


def test_consent_history_lists_records(world):
    ConsentRecordFactory(participant=world.a.participant, consent_version="v2.1")

    body = world.client(ME).get(url("consent", world, world.a.household.pk)).content.decode()

    assert "v2.1" in body


# --- exit and withdrawal


def test_exit_needs_confirmation(world):
    client = world.client(ADMIN)

    page = client.get(url("exit", world, world.a.participant.pk))
    response = client.post(url("exit", world, world.a.participant.pk), {"reason": "moved_away"})

    assert page.status_code == 200
    assert response.status_code == 200
    world.a.participant.refresh_from_db()
    assert world.a.participant.anonymised_at is None


def test_exit_anonymises_and_returns_to_the_household(world):
    response = world.client(ADMIN).post(
        url("exit", world, world.a.participant.pk), {"reason": "moved_away", "confirm": "on"}
    )

    assert response.status_code == 302
    world.a.participant.refresh_from_db()
    assert world.a.participant.first_name == "ANONYMISED"
    assert not ParticipantIdentity.objects.filter(participant=world.a.participant).exists()


def test_withdrawal_records_it_and_anonymises(world):
    ConsentRecordFactory(participant=world.a.participant)

    response = world.client(ME).post(
        url("withdraw", world, world.a.participant.pk), {"confirm": "on"}
    )

    assert response.status_code == 302
    assert ConsentRecord.objects.get(participant=world.a.participant).withdrawn_at is not None
    world.a.participant.refresh_from_db()
    assert world.a.participant.exit_reason == "consent_withdrawn"


def test_field_mentor_cannot_exit_participants(world):
    response = world.client(MENTOR).get(url("exit", world, world.a.participant.pk))
    assert response.status_code == 403


def test_anonymised_participant_shows_anonymised_in_the_list(world):
    world.client(ADMIN).post(
        url("exit", world, world.a.participant.pk), {"reason": "moved_away", "confirm": "on"}
    )

    client = world.client(ME)
    body = client.get(url("households", world)).content.decode()
    assert "ANONYMISED" in body
