"""Dashboard access: a view test for each ❌ in SPEC.md §7 that has a dashboard view, plus
Field Mentor area scoping (ADR 0010, ADR 0015).

❌ without a dashboard view (edit programme config, manage memberships, enrol participant, record
disbursement) are done only in the Django admin (superusers) or through Kobo; see ADR 0015.
"""

import datetime as dt

import pytest
from auditlog.models import LogEntry
from django.test import Client
from django.urls import reverse

from apps.core.models import Role, User
from apps.monitoring.models import MentorVisit
from tests.dashboard.conftest import NATIONAL_ID
from tests.factories import ProgrammeFactory, ProgrammeMembershipFactory, UserFactory

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world, *args):
    return reverse(f"dashboard:{name}", args=[world.programme.code, *args])


def record_pages(world):
    """Every page that shows record-level data (names)."""
    return [
        url("households", world),
        url("household", world, world.a.household.pk),
        url("businesses", world),
        url("business", world, world.a.business.pk),
        url("savings-groups", world),
        url("savings-group", world, world.a.group.pk),
    ]


# --- sign-in


def test_anonymous_users_are_sent_to_sign_in(world):
    for page in [url("overview", world), *record_pages(world)]:
        response = Client().get(page)
        assert response.status_code == 302
        assert response["Location"].startswith(reverse("login"))


def test_user_without_membership_cannot_open_the_overview(world):
    client = Client()
    client.force_login(UserFactory())

    assert client.get(url("overview", world)).status_code == 403


def test_superuser_without_membership_cannot_open_the_overview(world):
    client = Client()
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))

    assert client.get(url("overview", world)).status_code == 403


def test_unknown_programme_is_404(world):
    response = world.client(ADMIN).get(reverse("dashboard:overview", args=["NOPE"]))

    assert response.status_code == 404


def test_member_of_another_programme_cannot_open_this_one(world):
    client = Client()
    client.force_login(ProgrammeMembershipFactory(programme=ProgrammeFactory(), role=ADMIN).user)

    assert client.get(url("overview", world)).status_code == 403


# --- overview: every role may see it (§7 "View dashboards")


@pytest.mark.parametrize("role", list(Role))
def test_every_role_sees_the_overview(world, role):
    assert world.client(role).get(url("overview", world)).status_code == 200


# --- Government Viewer: aggregates only


def test_government_viewer_cannot_open_any_record_page(world):
    client = world.client(VIEWER)

    for page in record_pages(world):
        assert client.get(page).status_code == 403, page


def test_government_viewer_cannot_download_the_households_csv(world):
    assert world.client(VIEWER).get(url("export-households", world)).status_code == 403


def test_government_viewer_downloads_suppressed_aggregates(world):
    response = world.client(VIEWER).get(url("export-aggregates", world))

    body = response.content.decode()
    assert response.status_code == 200
    assert "<5" in body  # one participant per area
    assert NATIONAL_ID not in body


def test_government_viewer_overview_hides_small_numbers(world):
    body = world.client(VIEWER).get(url("overview", world)).content.decode()

    assert "&lt;5" in body
    assert world.a.participant.first_name not in body


# --- Field Mentor: own areas, no identity, no exports


def test_field_mentor_sees_only_households_in_assigned_areas(world):
    body = world.client(MENTOR).get(url("households", world)).content.decode()

    assert world.a.household.code in body
    assert world.b.household.code not in body


def test_field_mentor_cannot_open_records_outside_assigned_areas(world):
    client = world.client(MENTOR)

    assert client.get(url("household", world, world.b.household.pk)).status_code == 404
    assert client.get(url("business", world, world.b.business.pk)).status_code == 404
    assert client.get(url("savings-group", world, world.b.group.pk)).status_code == 404


def test_field_mentor_lists_only_own_businesses_and_groups(world):
    client = world.client(MENTOR)
    businesses = client.get(url("businesses", world)).content.decode()
    groups = client.get(url("savings-groups", world)).content.decode()

    assert world.a.business.code in businesses
    assert world.b.business.code not in businesses
    assert world.a.group.code in groups
    assert world.b.group.code not in groups


def test_field_mentor_overview_counts_only_assigned_areas(world):
    from apps.dashboard.selectors import overview_for_user

    overview = overview_for_user(world.users[MENTOR], world.programme)

    assert overview.participants.value == 1
    assert overview.active_businesses.value == 1


def test_field_mentor_never_sees_identity_data(world):
    body = world.client(MENTOR).get(url("household", world, world.a.household.pk)).content.decode()

    assert NATIONAL_ID not in body
    assert NATIONAL_ID[-3:] not in body  # not even masked
    assert "Reveal" not in body


def test_field_mentor_cannot_reveal_identity(world):
    response = world.client(MENTOR).post(
        url("reveal", world, world.a.participant.pk, "national_id")
    )

    assert response.status_code == 403


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_csv_export_are_refused(world, role):
    assert world.client(role).get(url("export-households", world)).status_code == 403


def test_field_mentor_cannot_download_aggregates(world):
    assert world.client(MENTOR).get(url("export-aggregates", world)).status_code == 403


# --- mentor visits: Field Mentors only, own areas


def test_field_mentor_records_a_visit_for_a_business_in_their_area(world):
    response = world.client(MENTOR).post(
        url("record-visit", world, world.a.business.pk),
        {"visited_on": dt.date(2026, 5, 1).isoformat(), "check_business_operating": "on"},
    )

    assert response.status_code == 302
    visit = MentorVisit.objects.get()
    assert visit.mentor == world.users[MENTOR]
    assert visit.checklist["business_operating"] is True
    assert visit.checklist["stock_available"] is False


def test_field_mentor_cannot_record_a_visit_outside_assigned_areas(world):
    response = world.client(MENTOR).get(url("record-visit", world, world.b.business.pk))

    assert response.status_code == 404


@pytest.mark.parametrize("role", [ADMIN, ME, VIEWER])
def test_other_roles_cannot_record_mentor_visits(world, role):
    response = world.client(role).post(
        url("record-visit", world, world.a.business.pk), {"visited_on": "2026-05-01"}
    )

    assert response.status_code == 403
    assert MentorVisit.objects.count() == 0


def test_visit_form_shows_service_errors(world):
    response = world.client(MENTOR).post(
        url("record-visit", world, world.a.business.pk), {"visited_on": "2999-01-01"}
    )

    assert response.status_code == 200
    assert MentorVisit.objects.count() == 0
    assert 'role="alert"' in response.content.decode()


# --- identity: masked, reveal audited


@pytest.mark.parametrize("role", [ADMIN, ME])
def test_admin_and_me_officer_see_masked_identity(world, role):
    body = world.client(role).get(url("household", world, world.a.household.pk)).content.decode()

    assert "•••••678" in body
    assert NATIONAL_ID not in body


def test_reveal_shows_the_value_and_writes_an_audit_entry(world):
    response = world.client(ME).post(
        url("reveal", world, world.a.participant.pk, "national_id"), HTTP_HX_REQUEST="true"
    )

    assert response.status_code == 200
    assert NATIONAL_ID in response.content.decode()
    assert "<html" not in response.content.decode()  # HTMX gets the fragment only
    assert response["Cache-Control"] == "no-store"
    assert LogEntry.objects.filter(action=LogEntry.Action.ACCESS).count() == 1


def test_reveal_needs_post(world):
    response = world.client(ME).get(url("reveal", world, world.a.participant.pk, "national_id"))

    assert response.status_code == 405


def test_reveal_of_unknown_field_is_404(world):
    response = world.client(ME).post(url("reveal", world, world.a.participant.pk, "first_name"))

    assert response.status_code == 404


# --- exports and support


@pytest.mark.parametrize("role", [ADMIN, ME])
def test_households_csv_has_codes_but_no_names_or_ids(world, role):
    response = world.client(role).get(url("export-households", world))

    body = response.content.decode()
    assert response.status_code == 200
    assert world.a.household.code in body
    assert world.a.participant.first_name not in body
    assert NATIONAL_ID not in body


@pytest.mark.parametrize("role", [ME, MENTOR, VIEWER])
def test_only_programme_admins_open_the_submissions_page(world, role):
    assert world.client(role).get(url("submissions", world)).status_code == 403


def test_programme_admin_opens_the_submissions_page(world):
    assert world.client(ADMIN).get(url("submissions", world)).status_code == 200
