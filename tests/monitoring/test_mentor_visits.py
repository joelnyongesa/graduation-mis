"""Mentor visits: only a Field Mentor covering the business's area, one per day (§6.4, §7)."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core.models import Role, User
from apps.core.services import set_membership_areas
from apps.monitoring.models import CHECKLIST_ITEMS, MentorVisit
from apps.monitoring.services import business_in_mentor_scope, record_mentor_visit
from tests.factories import (
    AdminAreaFactory,
    HouseholdFactory,
    ParticipantFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)
from tests.livelihoods.factories import BusinessFactory, BusinessOwnerFactory

DAY = dt.date(2026, 3, 10)
CHECKLIST = dict.fromkeys(CHECKLIST_ITEMS, True)


@pytest.fixture
def world(programme):
    """Two wards; the business's only owner lives in a village of ward 1."""
    top = AdminAreaFactory(programme=programme)
    sub = AdminAreaFactory.child_of(top)
    ward_1, ward_2 = AdminAreaFactory.child_of(sub), AdminAreaFactory.child_of(sub)
    village = AdminAreaFactory.child_of(ward_1)
    business = BusinessFactory(programme=programme, start_date=dt.date(2026, 2, 1))
    owner = ParticipantFactory(household=HouseholdFactory(programme=programme, area=village))
    BusinessOwnerFactory(business=business, participant=owner)
    return business, ward_1, ward_2


def mentor_on(programme, area):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.FIELD_MENTOR)
    set_membership_areas(membership, [area])
    return membership.user


def record(business, mentor, **overrides):
    kwargs = {"visited_on": DAY, "checklist": dict(CHECKLIST), "notes": ""}
    kwargs.update(overrides)
    return record_mentor_visit(business=business, mentor=mentor, **kwargs)


def test_field_mentor_records_visit_for_business_in_assigned_area(world):
    business, ward_1, _ = world
    mentor = mentor_on(business.programme, ward_1)
    visit = record(business, mentor, notes="Stock low")
    assert visit.mentor == mentor
    assert visit.checklist == CHECKLIST


def test_field_mentor_cannot_record_visit_outside_assigned_areas(world):
    business, _, ward_2 = world
    with pytest.raises(ValidationError) as exc:
        record(business, mentor_on(business.programme, ward_2))
    assert "mentor" in exc.value.message_dict
    assert not MentorVisit.objects.exists()


def test_business_is_in_scope_if_any_owner_lives_in_the_area(world):
    business, ward_1, ward_2 = world
    other_village = AdminAreaFactory.child_of(ward_2)
    second_owner = ParticipantFactory(
        household=HouseholdFactory(programme=business.programme, area=other_village)
    )
    BusinessOwnerFactory(business=business, participant=second_owner)
    assert business_in_mentor_scope(business, mentor_on(business.programme, ward_2))


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER, Role.GOVERNMENT_VIEWER])
def test_only_field_mentors_can_record_visits(world, role):
    business, _, _ = world
    user = ProgrammeMembershipFactory(programme=business.programme, role=role).user
    with pytest.raises(ValidationError):
        record(business, user)


def test_user_without_membership_cannot_record_visit(world):
    business, _, _ = world
    with pytest.raises(ValidationError):
        record(business, UserFactory())


def test_inactive_mentor_cannot_record_visit(world):
    business, ward_1, _ = world
    mentor = mentor_on(business.programme, ward_1)
    mentor.is_active = False
    mentor.save()
    with pytest.raises(ValidationError):
        record(business, mentor)


def test_visit_cannot_be_in_the_future(world):
    business, ward_1, _ = world
    with pytest.raises(ValidationError) as exc:
        record(business, mentor_on(business.programme, ward_1), visited_on=dt.date(2999, 1, 1))
    assert "visited_on" in exc.value.message_dict


def test_visit_cannot_be_before_the_business_started(world):
    business, ward_1, _ = world
    with pytest.raises(ValidationError) as exc:
        record(business, mentor_on(business.programme, ward_1), visited_on=dt.date(2026, 1, 31))
    assert "visited_on" in exc.value.message_dict


def test_second_visit_on_the_same_day_is_refused(world):
    business, ward_1, _ = world
    mentor = mentor_on(business.programme, ward_1)
    record(business, mentor)
    with pytest.raises(ValidationError) as exc:
        record(business, mentor)
    assert "visited_on" in exc.value.message_dict


def test_visits_on_different_days_are_allowed(world):
    business, ward_1, _ = world
    mentor = mentor_on(business.programme, ward_1)
    record(business, mentor)
    record(business, mentor, visited_on=DAY + dt.timedelta(days=7))
    assert MentorVisit.objects.count() == 2


@pytest.mark.parametrize(
    "checklist",
    [
        {k: True for k in CHECKLIST_ITEMS[:-1]},  # missing item
        {**CHECKLIST, "extra_item": True},  # unknown item
        {**CHECKLIST, "stock_available": "yes"},  # not a boolean
        ["business_operating"],  # not an object
    ],
    ids=["missing", "unknown", "not-boolean", "not-object"],
)
def test_checklist_must_answer_exactly_the_fixed_items_with_yes_or_no(world, checklist):
    business, ward_1, _ = world
    with pytest.raises(ValidationError) as exc:
        record(business, mentor_on(business.programme, ward_1), checklist=checklist)
    assert "checklist" in exc.value.message_dict


def test_database_allows_one_visit_per_business_per_day(world):
    business, _, _ = world
    mentor = UserFactory()
    MentorVisit.objects.create(
        business=business, mentor=mentor, visited_on=DAY, checklist=CHECKLIST
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        MentorVisit.objects.create(
            business=business, mentor=mentor, visited_on=DAY, checklist=CHECKLIST
        )


def test_visit_str_has_no_personal_data(world):
    business, ward_1, _ = world
    visit = record(business, mentor_on(business.programme, ward_1))
    assert str(visit) == f"{business.code} 2026-03-10"


@pytest.mark.django_db
def test_mentor_visit_admin_is_read_only_and_bounded(client, django_assert_max_num_queries):
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    for _ in range(5):
        MentorVisit.objects.create(
            business=BusinessFactory(), mentor=UserFactory(), visited_on=DAY, checklist=CHECKLIST
        )
    with django_assert_max_num_queries(12):
        assert client.get(reverse("admin:monitoring_mentorvisit_changelist")).status_code == 200
    assert client.get(reverse("admin:monitoring_mentorvisit_add")).status_code == 403


@pytest.mark.django_db
def test_graduation_criteria_cannot_be_deleted_in_the_admin(client):
    from tests.monitoring.factories import GraduationCriterionFactory

    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    criterion = GraduationCriterionFactory()
    url = reverse("admin:monitoring_graduationcriterion_delete", args=[criterion.pk])
    assert client.get(url).status_code == 403
