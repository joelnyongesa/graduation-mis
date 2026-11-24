"""Enrol participant wizard (wireframes 06, M07)."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Role
from apps.participants.models import ConsentRecord, Household, Participant, ParticipantIdentity
from tests.factories import AdminAreaFactory, CohortFactory, ProgrammeFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world):
    return reverse(f"dashboard:{name}", args=[world.programme.code])


def chain(area):
    path = []
    while area is not None:
        path.append(area)
        area = area.parent
    return list(reversed(path))


def enrol_data(world, **overrides):
    lowest = AdminAreaFactory.lowest_level_in(world.programme)
    data = {
        "consent_version": "v2.1 Kiswahili",
        "obtained_on": timezone.localdate().isoformat(),
        "method": "verbal_recorded",
        "consent_given": "on",
        "household_size": "5",
        "cohort": str(CohortFactory(programme=world.programme).pk),
        "first_name": "Synthetic",
        "last_name": "Person",
        "sex": "female",
        "year_of_birth": "1991",
        "national_id": "11223344",
        "phone_number": "+254700000111",
    }
    for level, area in enumerate(chain(lowest)):
        data[f"area_{level}"] = str(area.pk)
    for q in world.programme.eligibility_questions["questions"]:
        data[f"q_{q['key']}"] = "yes" if q["type"] == "boolean" else q["options"][0]["value"]
    return data | overrides


@pytest.mark.parametrize("role", [ADMIN, ME])
def test_enrolment_page_shows_the_five_steps(world, role):
    body = world.client(role).get(url("enrol", world)).content.decode()

    for step in ["Consent", "Household", "Eligibility", "Participant", "Review"]:
        assert step in body
    for level in world.programme.admin_level_names:
        assert level in body


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_enrolment_are_refused(world, role):
    assert world.client(role).get(url("enrol", world)).status_code == 403
    assert world.client(role).post(url("enrol", world), {}).status_code == 403


def test_enrolment_creates_household_participant_consent_and_identity(world):
    user = world.users[ME]
    households = Household.objects.count()

    response = world.client(ME).post(url("enrol", world), enrol_data(world))

    assert response.status_code == 302
    participant = Participant.objects.get(first_name="Synthetic")
    assert response["Location"] == reverse(
        "dashboard:household", args=[world.programme.code, participant.household_id]
    )
    assert Household.objects.count() == households + 1
    consent = ConsentRecord.objects.get(participant=participant)
    assert consent.obtained_by == user
    assert consent.consent_version == "v2.1 Kiswahili"
    assert ParticipantIdentity.objects.get(participant=participant).national_id == "11223344"


def test_enrolment_without_consent_creates_nothing(world):
    data = enrol_data(world)
    del data["consent_given"]
    before = (Household.objects.count(), Participant.objects.count())

    response = world.client(ME).post(url("enrol", world), data)

    assert response.status_code == 200
    assert "cannot be enrolled without consent" in response.content.decode()
    assert (Household.objects.count(), Participant.objects.count()) == before


def test_enrolment_refuses_an_area_outside_the_chosen_parent(world):
    other = AdminAreaFactory.lowest_level_in(world.programme)
    last = len(world.programme.admin_level_names) - 1
    data = enrol_data(world, **{f"area_{last}": str(other.pk)})

    response = world.client(ME).post(url("enrol", world), data)

    assert response.status_code == 200
    assert Participant.objects.filter(first_name="Synthetic").count() == 0


def test_future_consent_date_is_refused(world):
    tomorrow = (timezone.localdate() + dt.timedelta(days=2)).isoformat()

    response = world.client(ME).post(url("enrol", world), enrol_data(world, obtained_on=tomorrow))

    assert response.status_code == 200
    assert not Participant.objects.filter(first_name="Synthetic").exists()


def test_area_options_list_only_children_within_the_programme(world):
    lowest = AdminAreaFactory.lowest_level_in(world.programme)
    top = chain(lowest)[0]
    foreign = AdminAreaFactory(programme=ProgrammeFactory())

    response = world.client(ME).get(url("enrol-areas", world), {"area_0": str(top.pk)})
    foreign_response = world.client(ME).get(url("enrol-areas", world), {"area_0": str(foreign.pk)})

    body = response.content.decode()
    assert chain(lowest)[1].name in body
    assert foreign.name not in foreign_response.content.decode()
    assert world.a.household.area.name not in body  # another branch's village


def test_score_is_computed_on_the_server(world):
    answers = {
        f"q_{q['key']}": ("yes" if q["type"] == "boolean" else q["options"][0]["value"])
        for q in world.programme.eligibility_questions["questions"]
    }

    complete = world.client(ME).get(url("enrol-score", world), answers).content.decode()
    partial = world.client(ME).get(url("enrol-score", world), {}).content.decode()

    assert "Eligible" in complete or "Below the threshold" in complete
    assert "Answer every question" in partial
