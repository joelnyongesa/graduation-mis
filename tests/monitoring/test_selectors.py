"""Who sees which businesses, savings groups, disbursements, visits, surveys and results (§7)."""

import datetime as dt
from types import SimpleNamespace

import pytest

from apps.core.models import Role
from apps.core.services import set_membership_areas
from apps.livelihoods.selectors import (
    businesses_for_user,
    disbursements_for_user,
    savings_groups_for_user,
)
from apps.monitoring.models import MentorVisit
from apps.monitoring.selectors import (
    graduation_result_for_user,
    mentor_visits_for_user,
    outcome_surveys_for_user,
)
from tests.factories import (
    AdminAreaFactory,
    HouseholdFactory,
    ParticipantFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)
from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsGroupFactory,
)
from tests.monitoring.factories import OutcomeSurveyFactory

CHECKLIST = {"business_operating": True}


@pytest.fixture
def world(programme):
    """Ward 1 and ward 2, one village each. b1 is owned in ward 1, b2 in ward 2, and b12 by
    one owner in each ward."""
    top = AdminAreaFactory(programme=programme)
    sub = AdminAreaFactory.child_of(top)
    ward_1, ward_2 = AdminAreaFactory.child_of(sub), AdminAreaFactory.child_of(sub)
    v1, v2 = AdminAreaFactory.child_of(ward_1), AdminAreaFactory.child_of(ward_2)
    h1 = HouseholdFactory(programme=programme, area=v1)
    h2 = HouseholdFactory(programme=programme, area=v2)
    p1, p2 = ParticipantFactory(household=h1), ParticipantFactory(household=h2)
    b1, b2, b12 = (BusinessFactory(programme=programme) for _ in range(3))
    for business, owner in ((b1, p1), (b2, p2), (b12, p1), (b12, p2)):
        BusinessOwnerFactory(business=business, participant=owner)
    mentor = UserFactory()
    return SimpleNamespace(
        programme=programme,
        ward_1=ward_1,
        h1=h1,
        h2=h2,
        b1=b1,
        b2=b2,
        b12=b12,
        g1=SavingsGroupFactory(programme=programme, area=v1),
        g2=SavingsGroupFactory(programme=programme, area=ward_2),
        d1=DisbursementFactory(business=b1),
        d2=DisbursementFactory(business=b2),
        v1=MentorVisit.objects.create(
            business=b1, mentor=mentor, visited_on=dt.date(2026, 3, 1), checklist=CHECKLIST
        ),
        v2=MentorVisit.objects.create(
            business=b2, mentor=mentor, visited_on=dt.date(2026, 3, 1), checklist=CHECKLIST
        ),
        s1=OutcomeSurveyFactory(household=h1),
        s2=OutcomeSurveyFactory(household=h2),
    )


def member(world, role):
    membership = ProgrammeMembershipFactory(programme=world.programme, role=role)
    if role == Role.FIELD_MENTOR:
        set_membership_areas(membership, [world.ward_1])
    return membership.user


def seen(world, user):
    p = world.programme
    return {
        "businesses": list(businesses_for_user(user, p)),
        "groups": set(savings_groups_for_user(user, p)),
        "disbursements": set(disbursements_for_user(user, p)),
        "visits": set(mentor_visits_for_user(user, p)),
        "surveys": set(outcome_surveys_for_user(user, p)),
    }


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER])
def test_admin_and_me_officer_see_every_record(world, role):
    got = seen(world, member(world, role))
    assert set(got["businesses"]) == {world.b1, world.b2, world.b12}
    assert got["groups"] == {world.g1, world.g2}
    assert got["disbursements"] == {world.d1, world.d2}
    assert got["visits"] == {world.v1, world.v2}
    assert got["surveys"] == {world.s1, world.s2}


def test_field_mentor_sees_only_records_in_assigned_areas(world):
    got = seen(world, member(world, Role.FIELD_MENTOR))
    assert sorted(got["businesses"], key=str) == sorted([world.b1, world.b12], key=str)
    assert got["groups"] == {world.g1}
    assert got["disbursements"] == {world.d1}
    assert got["visits"] == {world.v1}
    assert got["surveys"] == {world.s1}


def test_business_with_two_owners_in_scope_is_listed_once(world):
    BusinessOwnerFactory(business=world.b12, participant=ParticipantFactory(household=world.h1))
    businesses = list(businesses_for_user(member(world, Role.FIELD_MENTOR), world.programme))
    assert businesses.count(world.b12) == 1


@pytest.mark.parametrize("user_kind", ["government_viewer", "no_membership"])
def test_government_viewer_and_outsiders_see_no_records(world, user_kind):
    user = UserFactory() if user_kind == "no_membership" else member(world, Role.GOVERNMENT_VIEWER)
    assert all(not rows for rows in seen(world, user).values())


def test_records_of_another_programme_never_appear(world):
    other = BusinessFactory()
    assert other not in businesses_for_user(member(world, Role.PROGRAMME_ADMIN), world.programme)


def test_field_mentor_gets_graduation_result_only_in_assigned_areas(world):
    mentor = member(world, Role.FIELD_MENTOR)
    assert graduation_result_for_user(mentor, world.programme, world.h1.pk) is not None
    assert graduation_result_for_user(mentor, world.programme, world.h2.pk) is None


def test_government_viewer_gets_no_graduation_result(world):
    viewer = member(world, Role.GOVERNMENT_VIEWER)
    assert graduation_result_for_user(viewer, world.programme, world.h1.pk) is None


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.FIELD_MENTOR])
def test_lists_have_no_n_plus_one(world, role, django_assert_max_num_queries):
    for _ in range(4):
        business = BusinessFactory(programme=world.programme)
        BusinessOwnerFactory(business=business, participant=world.h1.participants.first())
        DisbursementFactory(business=business)
    user = member(world, role)
    p = world.programme
    with django_assert_max_num_queries(3):  # membership, businesses, owners
        [list(b.owners.all()) for b in businesses_for_user(user, p)]
    with django_assert_max_num_queries(2):
        [(d.business.code, d.recorded_by.email) for d in disbursements_for_user(user, p)]
    with django_assert_max_num_queries(2):
        [g.area.name for g in savings_groups_for_user(user, p)]
    with django_assert_max_num_queries(2):
        [(v.business.code, v.mentor.email) for v in mentor_visits_for_user(user, p)]
    with django_assert_max_num_queries(2):
        [s.household.code for s in outcome_surveys_for_user(user, p)]
