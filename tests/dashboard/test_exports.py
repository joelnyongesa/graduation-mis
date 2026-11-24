"""CSV downloads: columns, no personal data, and §7 export rights (ADR 0015, ADR 0016)."""

import csv
import io

import pytest
from django.urls import reverse

from apps.core.models import Role
from apps.participants.models import ParticipantIdentity
from tests.dashboard.conftest import NATIONAL_ID
from tests.livelihoods.factories import SavingsGroupMembershipFactory
from tests.monitoring.factories import GraduationCriterionFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)

RECORD_EXPORTS = ["export-overview", "export-households", "export-businesses", "export-graduation"]


def url(name, world, *args, query=""):
    return reverse(f"dashboard:{name}", args=[world.programme.code, *args]) + query


def rows(response):
    return list(csv.reader(io.StringIO(response.content.decode())))


def assert_no_personal_data(world, response):
    body = response.content.decode()
    phone = ParticipantIdentity.objects.get(participant=world.a.participant).phone_number
    for secret in [
        world.a.participant.first_name,
        world.a.participant.last_name,
        NATIONAL_ID,
        phone,
    ]:
        assert secret not in body


@pytest.mark.parametrize(
    ("name", "header"),
    [
        (
            "export-overview",
            ["cohort", "start_date", "end_date", "enrolled", "graduated", "graduation_rate"],
        ),
        (
            "export-households",
            [
                "household_code",
                "area_code",
                "area_name",
                "size",
                "eligibility_score",
                "participants",
                "graduated",
            ],
        ),
        (
            "export-businesses",
            [
                "business_code",
                "name",
                "type",
                "status",
                "start_date",
                "owners",
                "tranches",
                "seed_capital_disbursed",
                "last_visit",
            ],
        ),
    ],
)
@pytest.mark.parametrize("role", [ADMIN, ME])
def test_record_exports_have_the_documented_columns(world, name, header, role):
    response = world.client(role).get(url(name, world))

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    assert rows(response)[0] == header
    assert_no_personal_data(world, response)


def test_households_csv_lists_codes(world):
    body = world.client(ME).get(url("export-households", world)).content.decode()

    assert world.a.household.code in body and world.b.household.code in body


def test_businesses_csv_totals_seed_capital(world):
    data = rows(world.client(ME).get(url("export-businesses", world)))

    assert {r[7] for r in data[1:]} == {"15000.00"}


def test_graduation_csv_has_one_column_per_active_criterion(world):
    GraduationCriterionFactory(programme=world.programme)

    data = rows(world.client(ME).get(url("export-graduation", world)))

    assert data[0] == ["household_code", "monthly_income", "result"]
    assert {r[1] for r in data[1:]} == {"missing"}  # no surveys yet
    assert {r[2] for r in data[1:]} == {"1 not met"}


def test_graduation_csv_can_be_limited_to_a_cohort(world):
    cohort = world.a.participant.cohort

    data = rows(world.client(ME).get(url("export-graduation", world, query=f"?cohort={cohort.pk}")))

    assert [r[0] for r in data[1:]] == [world.a.household.code]


def test_graduation_csv_meets_filter_keeps_only_eligible_households(world):
    GraduationCriterionFactory(programme=world.programme)

    data = rows(world.client(ME).get(url("export-graduation", world, query="?meets=1")))

    assert data[1:] == []  # nobody has a survey, so nobody meets all


def test_savings_group_csv_lists_members_by_code(world):
    SavingsGroupMembershipFactory(group=world.a.group, participant=world.a.participant)

    response = world.client(ME).get(url("export-savings-group", world, world.a.group.pk))

    data = rows(response)
    assert data[0] == ["participant_code", "joined_on", "left_on", "saved", "loan_balance"]
    assert data[1][0] == world.a.participant.code
    assert_no_personal_data(world, response)


def test_savings_group_csv_of_unknown_group_is_404(world):
    response = world.client(ME).get(
        url("export-savings-group", world, "00000000-0000-0000-0000-000000000000")
    )

    assert response.status_code == 404


@pytest.mark.parametrize("name", RECORD_EXPORTS)
@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_csv_rights_cannot_export_records(world, name, role):
    assert world.client(role).get(url(name, world)).status_code == 403


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_csv_rights_cannot_export_a_savings_group(world, role):
    response = world.client(role).get(url("export-savings-group", world, world.a.group.pk))

    assert response.status_code == 403


def test_government_viewer_exports_suppressed_aggregates(world):
    response = world.client(VIEWER).get(url("export-aggregates", world, query="?group=cohort"))

    data = rows(response)
    assert response.status_code == 200
    assert data[0] == ["cohort", "enrolled", "active_businesses", "graduated", "rate"]
    assert "<5" in response.content.decode()
    assert_no_personal_data(world, response)


def test_field_mentor_cannot_export_aggregates(world):
    assert world.client(MENTOR).get(url("export-aggregates", world)).status_code == 403


def test_anonymous_users_cannot_export(world):
    from django.test import Client

    response = Client().get(url("export-households", world))

    assert response.status_code == 302
