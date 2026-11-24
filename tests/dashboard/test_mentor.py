"""Field Mentor home and the mentor visit form (wireframes 13 and 14; ADR 0016)."""

import pytest
from django.urls import reverse

from apps.core.models import Role
from apps.livelihoods.models import BusinessStatus
from apps.monitoring.models import CHECKLIST_ITEMS, MentorVisit
from tests.dashboard.conftest import build_side

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world):
    return reverse(f"dashboard:{name}", args=[world.programme.code])


def answers(**override):
    data = {f"check_{item}": "yes" for item in CHECKLIST_ITEMS}
    data.update(override)
    return data


def test_mentor_home_greets_and_lists_only_own_businesses(world):
    body = world.client(MENTOR).get(url("mentor-home", world)).content.decode()

    greeting = "Habari" if world.programme.country_code == "KE" else "Hello"
    assert greeting in body
    assert "Visits due" in body
    assert world.a.business.name in body
    assert world.b.business.name not in body
    assert world.a.household.area.name in body  # assigned area chip


def test_mentor_home_marks_overdue_businesses_and_pending_tranches(world):
    body = world.client(MENTOR).get(url("mentor-home", world)).content.decode()

    assert 'class="days late"' in body  # never visited since it started in February
    assert "tranche 2 pending" in body


@pytest.mark.parametrize("role", [ADMIN, ME, VIEWER])
def test_other_roles_cannot_open_the_mentor_home(world, role):
    assert world.client(role).get(url("mentor-home", world)).status_code == 403


@pytest.mark.parametrize("role", [ADMIN, ME, VIEWER])
def test_other_roles_cannot_record_visits(world, role):
    client = world.client(role)
    data = {"business": str(world.a.business.pk), "visited_on": "2026-05-01", "status": "active"}

    assert client.get(url("visit-new", world)).status_code == 403
    assert client.post(url("visit-new", world), answers(**data)).status_code == 403
    assert MentorVisit.objects.count() == 0


def test_visit_form_lists_only_businesses_in_assigned_areas(world):
    body = world.client(MENTOR).get(url("visit-new", world)).content.decode()

    assert world.a.business.code in body
    assert world.b.business.code not in body
    assert "<span data-answered>0</span> of 5 checklist items answered" in body


def test_visit_form_preselects_the_business_from_visits_due(world):
    body = (
        world.client(MENTOR)
        .get(url("visit-new", world), {"business": str(world.a.business.pk)})
        .content.decode()
    )

    assert f'value="{world.a.business.pk}" selected' in body


def test_saving_a_visit_records_it_and_the_status_after_the_visit(world):
    client = world.client(MENTOR)
    data = answers(
        business=str(world.a.business.pk),
        visited_on="2026-05-01",
        status="struggling",
        check_separate_cash_box="no",
        notes="Stock looked thin.",
    )

    response = client.post(url("visit-new", world), data)

    visit = MentorVisit.objects.get()
    assert response.status_code == 302
    assert f"saved={visit.pk}" in response["Location"]
    assert visit.source == "web"
    assert visit.mentor == world.users[MENTOR]
    assert visit.checklist["separate_cash_box"] is False
    assert visit.checklist["business_open"] is True
    world.a.business.refresh_from_db()
    assert world.a.business.status == BusinessStatus.STRUGGLING

    saved = client.get(response["Location"]).content.decode()
    assert "Visit saved" in saved
    assert world.a.business.name in saved


def test_every_checklist_item_needs_an_answer(world):
    data = answers(business=str(world.a.business.pk), visited_on="2026-05-01", status="active")
    del data["check_stock_adequate"]

    response = world.client(MENTOR).post(url("visit-new", world), data)

    body = response.content.decode()
    assert response.status_code == 200
    assert "Answer yes or no." in body
    assert "<span data-answered>4</span> of 5 checklist items answered" in body
    assert MentorVisit.objects.count() == 0


def test_business_outside_assigned_areas_cannot_be_chosen(world):
    data = answers(business=str(world.b.business.pk), visited_on="2026-05-01", status="active")

    response = world.client(MENTOR).post(url("visit-new", world), data)

    assert response.status_code == 200
    assert MentorVisit.objects.count() == 0


def test_service_errors_are_shown_and_nothing_changes(world):
    data = answers(business=str(world.a.business.pk), visited_on="2999-01-01", status="closed")

    response = world.client(MENTOR).post(url("visit-new", world), data)

    assert "A visit cannot be in the future." in response.content.decode()
    world.a.business.refresh_from_db()
    assert world.a.business.status == BusinessStatus.ACTIVE
    assert MentorVisit.objects.count() == 0


def test_saved_screen_ignores_another_mentors_visit_ids(world):
    response = world.client(MENTOR).get(url("visit-new", world), {"saved": "not-a-uuid"})

    assert "Save visit" in response.content.decode()


def test_mentor_home_query_count_is_bounded(world, django_assert_max_num_queries):
    from apps.core.models import ProgrammeMembership
    from apps.core.services import set_membership_areas

    areas = [world.a.household.area]
    for i in range(5):
        areas.append(build_side(world.programme, f"6{i:07d}").household.area)
    set_membership_areas(
        ProgrammeMembership.objects.get(user=world.users[MENTOR], programme=world.programme), areas
    )
    client = world.client(MENTOR)

    with django_assert_max_num_queries(14):
        assert client.get(url("mentor-home", world)).status_code == 200
