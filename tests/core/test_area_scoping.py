"""Field Mentor area scoping (SPEC.md §7): a mentor sees their areas and everything below them."""

from dataclasses import dataclass

import pytest

from apps.core.models import AdminArea, Role
from apps.core.selectors import area_subtree_q, areas_for_user
from apps.core.services import set_membership_areas
from apps.participants.models import Household
from tests.factories import (
    AdminAreaFactory,
    HouseholdFactory,
    ProgrammeFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)


@dataclass
class Tree:
    """top ─┬─ s1 ─┬─ w1 ─┬─ v1
    │      │      └─ v2
    │      └─ w2 ─── v3
    └─ s2 ─── w3 ─── v4
    """

    top: AdminArea
    s1: AdminArea
    s2: AdminArea
    w1: AdminArea
    w2: AdminArea
    w3: AdminArea
    v1: AdminArea
    v2: AdminArea
    v3: AdminArea
    v4: AdminArea

    def all(self) -> set[AdminArea]:
        return set(vars(self).values())


@pytest.fixture
def tree(programme):
    top = AdminAreaFactory(programme=programme)
    s1, s2 = AdminAreaFactory.child_of(top), AdminAreaFactory.child_of(top)
    w1, w2, w3 = (AdminAreaFactory.child_of(p) for p in (s1, s1, s2))
    v1, v2, v3, v4 = (AdminAreaFactory.child_of(p) for p in (w1, w1, w2, w3))
    return Tree(top, s1, s2, w1, w2, w3, v1, v2, v3, v4)


def mentor_on(programme, *areas):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.FIELD_MENTOR)
    set_membership_areas(membership, areas)
    return membership.user


def test_field_mentor_sees_assigned_ward_and_its_villages_only(programme, tree):
    user = mentor_on(programme, tree.w1)
    assert set(areas_for_user(user, programme)) == {tree.w1, tree.v1, tree.v2}


def test_field_mentor_cannot_see_a_sibling_ward(programme, tree):
    user = mentor_on(programme, tree.w1)
    visible = set(areas_for_user(user, programme))
    assert tree.w2 not in visible
    assert tree.v3 not in visible
    assert tree.s1 not in visible  # parents are not included


def test_field_mentor_with_two_areas_sees_both_subtrees(programme, tree):
    user = mentor_on(programme, tree.w1, tree.s2)
    assert set(areas_for_user(user, programme)) == {
        tree.w1,
        tree.v1,
        tree.v2,
        tree.s2,
        tree.w3,
        tree.v4,
    }


def test_field_mentor_on_the_top_level_sees_the_whole_tree(programme, tree):
    user = mentor_on(programme, tree.top)
    assert set(areas_for_user(user, programme)) == tree.all()


def test_field_mentor_on_a_lowest_level_area_sees_only_that_area(programme, tree):
    user = mentor_on(programme, tree.v3)
    assert set(areas_for_user(user, programme)) == {tree.v3}


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER, Role.GOVERNMENT_VIEWER])
def test_unscoped_roles_see_every_area_of_the_programme(programme, tree, role):
    user = ProgrammeMembershipFactory(programme=programme, role=role).user
    assert set(areas_for_user(user, programme)) == tree.all()


def test_areas_of_another_programme_never_appear(programme, tree):
    other = AdminAreaFactory(programme=ProgrammeFactory())
    user = ProgrammeMembershipFactory(programme=programme, role=Role.PROGRAMME_ADMIN).user
    assert other not in set(areas_for_user(user, programme))


def test_user_without_membership_sees_no_areas(programme, tree):
    assert not areas_for_user(UserFactory(), programme).exists()


def test_area_subtree_q_scopes_households_by_their_area(programme, tree):
    inside = HouseholdFactory(programme=programme, area=tree.v1)
    outside = HouseholdFactory(programme=programme, area=tree.v3)
    found = set(Household.objects.filter(area_subtree_q([tree.w1], field="area")))
    assert inside in found
    assert outside not in found


def test_area_subtree_q_with_no_areas_matches_nothing(programme, tree):
    HouseholdFactory(programme=programme, area=tree.v1)
    assert not Household.objects.filter(area_subtree_q([], field="area")).exists()


def test_areas_for_user_runs_a_bounded_number_of_queries(
    programme, tree, django_assert_max_num_queries
):
    user = mentor_on(programme, tree.w1, tree.s2)
    with django_assert_max_num_queries(2):
        areas = list(areas_for_user(user, programme))
        [a.parent for a in areas]
