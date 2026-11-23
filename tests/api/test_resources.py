"""What API v1 returns: fields, filters, pagination and query counts (SPEC.md §9, ADR 0013)."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AdminArea
from apps.participants.models import ParticipantIdentity, ParticipantStatus
from tests.api.conftest import RESOURCES, SECRET_NOTE, build_world, key_client
from tests.factories import AdminAreaFactory, CohortFactory, ParticipantFactory


def list_url(resource: str) -> str:
    return reverse(f"api:{resource}-list", kwargs={"version": "v1"})


IDENTITY_AND_NAME_FIELDS = {"first_name", "last_name", "national_id", "phone_number"}


def test_participants_never_include_names_or_identity_fields(world):
    response = key_client(world.programme).get(list_url("participant"))
    row = response.json()["results"][0]

    assert IDENTITY_AND_NAME_FIELDS.isdisjoint(row)
    assert set(row) == {
        "id",
        "code",
        "household",
        "cohort",
        "sex",
        "year_of_birth",
        "status",
        "exit_reason",
        "anonymised_at",
        "updated_at",
    }


@pytest.mark.parametrize("resource", RESOURCES)
def test_no_resource_body_contains_names_identity_or_notes(world, resource):
    """§7/§8: no names, national ID or phone anywhere in the API; visit notes stay out too."""
    participant = world.participant
    identity = ParticipantIdentity.objects.get(participant=participant)
    body = key_client(world.programme).get(list_url(resource)).content.decode()

    for secret in [
        participant.first_name,
        participant.last_name,
        identity.national_id,
        identity.phone_number,
        SECRET_NOTE,
    ]:
        assert secret not in body
    assert IDENTITY_AND_NAME_FIELDS.isdisjoint(_keys(key_client(world.programme), resource))


def _keys(client, resource):
    return set(client.get(list_url(resource)).json()["results"][0])


def test_business_lists_its_owners(world):
    row = key_client(world.programme).get(list_url("business")).json()["results"][0]

    assert row["owners"] == [str(world.participant.pk)]


def test_money_is_a_decimal_string(world):
    row = key_client(world.programme).get(list_url("disbursement")).json()["results"][0]

    assert row["amount"] == "15000.00"


# --- filters


@pytest.mark.parametrize("resource", RESOURCES)
def test_updated_since_returns_only_rows_changed_at_or_after_it(world, resource):
    client = key_client(world.programme)
    future = (timezone.now() + dt.timedelta(minutes=5)).isoformat()
    past = (timezone.now() - dt.timedelta(days=1)).isoformat()

    assert client.get(list_url(resource), {"updated_since": future}).json()["count"] == 0
    assert client.get(list_url(resource), {"updated_since": past}).json()["count"] >= 1


def test_bad_updated_since_is_a_validation_error(world):
    response = key_client(world.programme).get(
        list_url("household"), {"updated_since": "yesterday"}
    )

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "updated_since" in error["details"]


def test_area_filter_includes_everything_below_the_area(world):
    top = world.household.area
    while top.parent_id is not None:
        top = top.parent
    build_world(world.programme)  # a second household in a different top-level area
    client = key_client(world.programme)

    for resource in ["household", "participant", "savings-group"]:
        rows = client.get(list_url(resource), {"area": str(top.pk)}).json()["results"]
        assert len(rows) == 1, resource


def test_area_filter_with_a_foreign_area_matches_nothing(world):
    other = AdminAreaFactory()  # another programme
    response = key_client(world.programme).get(list_url("household"), {"area": str(other.pk)})

    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_participant_filters_by_cohort_and_status(world):
    cohort = CohortFactory(programme=world.programme)
    ParticipantFactory(
        household__programme=world.programme, cohort=cohort, status=ParticipantStatus.ACTIVE
    )
    client = key_client(world.programme)

    by_cohort = client.get(list_url("participant"), {"cohort": str(cohort.pk)}).json()
    by_status = client.get(list_url("participant"), {"status": "active"}).json()

    assert by_cohort["count"] == 1
    assert by_status["count"] == 1
    assert by_status["results"][0]["status"] == "active"


def test_business_filters_by_status(world):
    client = key_client(world.programme)

    assert client.get(list_url("business"), {"status": "active"}).json()["count"] == 1
    assert client.get(list_url("business"), {"status": "closed"}).json()["count"] == 0


def test_survey_filters_by_round(world):
    client = key_client(world.programme)

    assert client.get(list_url("survey"), {"round": "baseline"}).json()["count"] == 1
    assert client.get(list_url("survey"), {"round": "endline"}).json()["count"] == 0


# --- pagination


@pytest.fixture
def many_areas(world):
    AdminArea.objects.bulk_create(
        AdminArea(programme=world.programme, level=0, name=f"Bulk {i}", code=f"BULK-{i:04d}")
        for i in range(210)
    )


def test_pages_hold_50_rows_by_default(world, many_areas):
    body = key_client(world.programme).get(list_url("area")).json()

    assert len(body["results"]) == 50
    assert body["next"] is not None


def test_page_size_is_capped_at_200(world, many_areas):
    body = key_client(world.programme).get(list_url("area"), {"page_size": 1000}).json()

    assert len(body["results"]) == 200


# --- query counts


@pytest.mark.parametrize("resource", RESOURCES)
def test_list_query_count_does_not_grow_with_rows(world, resource, django_assert_max_num_queries):
    for _ in range(3):
        build_world(world.programme)
    client = key_client(world.programme)

    # Key lookup + programme + count + page (+ one prefetch for business owners).
    with django_assert_max_num_queries(6):
        response = client.get(list_url(resource))

    assert response.json()["count"] >= 4
