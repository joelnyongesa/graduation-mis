"""Participants admin screens."""

import pytest
from django.contrib import admin
from django.urls import NoReverseMatch, reverse

from apps.core.models import User
from apps.participants.models import ParticipantIdentity
from tests.factories import (
    CohortFactory,
    ConsentRecordFactory,
    HouseholdFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client_logged_in(client):
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    return client


def make_rows(programme, count=5):
    for _ in range(count):
        household = HouseholdFactory(programme=programme)
        ConsentRecordFactory(participant=ParticipantFactory(household=household))


@pytest.mark.parametrize("model", ["cohort", "household", "participant"])
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client_logged_in, programme, django_assert_max_num_queries, model
):
    make_rows(programme)

    with django_assert_max_num_queries(12):
        response = admin_client_logged_in.get(reverse(f"admin:participants_{model}_changelist"))

    assert response.status_code == 200


@pytest.mark.parametrize("model", ["household", "participant"])
def test_households_and_participants_cannot_be_added_in_the_admin(admin_client_logged_in, model):
    response = admin_client_logged_in.get(reverse(f"admin:participants_{model}_add"))

    assert response.status_code == 403


def test_participant_change_page_shows_consent_but_not_identity(admin_client_logged_in):
    identity = ParticipantIdentityFactory(national_id="NID-77700001", phone_number="+254799000111")
    ConsentRecordFactory(participant=identity.participant, consent_version="v7")

    response = admin_client_logged_in.get(
        reverse("admin:participants_participant_change", args=[identity.participant.pk])
    )

    page = response.content.decode()
    assert response.status_code == 200
    assert "v7" in page
    assert "NID-77700001" not in page
    assert "+254799000111" not in page


def test_participant_identity_has_no_admin_screen():
    assert not admin.site.is_registered(ParticipantIdentity)
    with pytest.raises(NoReverseMatch):
        reverse("admin:participants_participantidentity_changelist")


def test_participant_search_does_not_match_names(admin_client_logged_in):
    ParticipantFactory(first_name="Uniquename")

    response = admin_client_logged_in.get(
        reverse("admin:participants_participant_changelist"), {"q": "Uniquename"}
    )

    assert "0 results" in response.content.decode()


def test_cohort_can_be_added_in_the_admin(admin_client_logged_in, programme):
    response = admin_client_logged_in.post(
        reverse("admin:participants_cohort_add"),
        {
            "programme": programme.pk,
            "name": "2027 intake",
            "start_date": "2027-01-01",
            "end_date": "2028-06-30",
        },
    )

    assert response.status_code == 302
    assert programme.cohorts.filter(name="2027 intake").exists()


def test_cohort_admin_rejects_end_before_start(admin_client_logged_in):
    cohort = CohortFactory.build()
    response = admin_client_logged_in.post(
        reverse("admin:participants_cohort_add"),
        {
            "programme": CohortFactory().programme.pk,
            "name": cohort.name,
            "start_date": "2027-01-01",
            "end_date": "2026-01-01",
        },
    )

    assert response.status_code == 200
    assert "Constraint" in response.content.decode() or "end" in response.content.decode()
