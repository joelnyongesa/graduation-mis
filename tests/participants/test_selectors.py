"""Who sees which households, participants and identity data (SPEC.md §7)."""

import uuid
from types import SimpleNamespace

import pytest

from apps.core.models import Role
from apps.core.services import set_membership_areas
from apps.participants.selectors import (
    MaskedIdentity,
    get_participant_for_user,
    households_for_user,
    masked_identity_for_user,
    participants_for_user,
)
from tests.factories import (
    AdminAreaFactory,
    HouseholdFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)

UNSCOPED_NAME_ROLES = [Role.PROGRAMME_ADMIN, Role.ME_OFFICER]


@pytest.fixture
def world(programme):
    """Two wards under one sub-county; one village, household and participant in each ward."""
    top = AdminAreaFactory(programme=programme)
    sub = AdminAreaFactory.child_of(top)
    ward_1, ward_2 = AdminAreaFactory.child_of(sub), AdminAreaFactory.child_of(sub)
    village_1, village_2 = AdminAreaFactory.child_of(ward_1), AdminAreaFactory.child_of(ward_2)
    h1 = HouseholdFactory(programme=programme, area=village_1)
    h2 = HouseholdFactory(programme=programme, area=village_2)
    return SimpleNamespace(
        programme=programme,
        ward_1=ward_1,
        h1=h1,
        h2=h2,
        p1=ParticipantFactory(household=h1),
        p2=ParticipantFactory(household=h2),
    )


def member(world, role):
    membership = ProgrammeMembershipFactory(programme=world.programme, role=role)
    if role == Role.FIELD_MENTOR:
        set_membership_areas(membership, [world.ward_1])
    return membership.user


@pytest.mark.parametrize("role", UNSCOPED_NAME_ROLES)
def test_admin_and_me_officer_see_every_household_and_participant(world, role):
    user = member(world, role)
    assert set(households_for_user(user, world.programme)) == {world.h1, world.h2}
    assert set(participants_for_user(user, world.programme)) == {world.p1, world.p2}


def test_field_mentor_sees_households_in_assigned_areas(world):
    user = member(world, Role.FIELD_MENTOR)
    assert world.h1 in set(households_for_user(user, world.programme))


def test_field_mentor_cannot_view_households_outside_assigned_areas(world):
    user = member(world, Role.FIELD_MENTOR)
    assert set(households_for_user(user, world.programme)) == {world.h1}


def test_field_mentor_cannot_view_participants_outside_assigned_areas(world):
    user = member(world, Role.FIELD_MENTOR)
    assert set(participants_for_user(user, world.programme)) == {world.p1}


def test_government_viewer_cannot_view_households_or_participants(world):
    user = member(world, Role.GOVERNMENT_VIEWER)
    assert not households_for_user(user, world.programme).exists()
    assert not participants_for_user(user, world.programme).exists()


def test_user_without_membership_sees_no_participants(world):
    assert not participants_for_user(UserFactory(), world.programme).exists()
    assert not households_for_user(UserFactory(), world.programme).exists()


def test_records_of_another_programme_never_appear(world):
    other_participant = ParticipantFactory(household=HouseholdFactory(programme=ProgrammeFactory()))
    user = member(world, Role.PROGRAMME_ADMIN)
    assert other_participant not in set(participants_for_user(user, world.programme))
    assert other_participant.household not in set(households_for_user(user, world.programme))


def test_get_participant_for_user_returns_a_participant_in_scope(world):
    user = member(world, Role.FIELD_MENTOR)
    assert get_participant_for_user(user, world.programme, world.p1.pk) == world.p1


def test_field_mentor_cannot_get_a_participant_outside_assigned_areas(world):
    user = member(world, Role.FIELD_MENTOR)
    assert get_participant_for_user(user, world.programme, world.p2.pk) is None


def test_government_viewer_cannot_get_a_participant(world):
    user = member(world, Role.GOVERNMENT_VIEWER)
    assert get_participant_for_user(user, world.programme, world.p1.pk) is None


def test_get_participant_for_user_returns_none_for_unknown_id(world):
    user = member(world, Role.PROGRAMME_ADMIN)
    assert get_participant_for_user(user, world.programme, uuid.uuid4()) is None


@pytest.mark.parametrize("role", UNSCOPED_NAME_ROLES)
def test_admin_and_me_officer_see_masked_identity(world, role):
    ParticipantIdentityFactory(
        participant=world.p1, national_id="12345678", phone_number="+254700000123"
    )
    masked = masked_identity_for_user(member(world, role), world.p1)
    assert masked == MaskedIdentity(national_id="•••••678", phone_number="•••••123")


@pytest.mark.parametrize("role", [Role.FIELD_MENTOR, Role.GOVERNMENT_VIEWER])
def test_field_mentor_and_government_viewer_cannot_view_identity(world, role):
    ParticipantIdentityFactory(participant=world.p1)
    assert masked_identity_for_user(member(world, role), world.p1) is None


def test_masked_identity_is_none_when_participant_has_no_identity(world):
    assert masked_identity_for_user(member(world, Role.PROGRAMME_ADMIN), world.p1) is None


def test_masked_identity_needs_membership_of_the_participants_programme(world):
    ParticipantIdentityFactory(participant=world.p1)
    outsider = ProgrammeMembershipFactory(role=Role.PROGRAMME_ADMIN).user  # another programme
    assert masked_identity_for_user(outsider, world.p1) is None


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.FIELD_MENTOR])
def test_participant_list_has_no_n_plus_one(world, role, django_assert_max_num_queries):
    for _ in range(5):
        ParticipantFactory(
            household=HouseholdFactory(programme=world.programme, area=world.h1.area)
        )
    user = member(world, role)
    with django_assert_max_num_queries(2):
        rows = list(participants_for_user(user, world.programme))
        [(p.household.area.name, p.cohort.name) for p in rows]


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.FIELD_MENTOR])
def test_household_list_has_no_n_plus_one(world, role, django_assert_max_num_queries):
    for _ in range(5):
        HouseholdFactory(programme=world.programme, area=world.h1.area)
    user = member(world, role)
    with django_assert_max_num_queries(2):
        [h.area.name for h in households_for_user(user, world.programme)]
