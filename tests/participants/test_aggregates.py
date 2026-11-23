"""Participant counts: exact for programme staff, suppressed for Government Viewers (ADR 0011)."""

import pytest
from django.core.exceptions import PermissionDenied

from apps.core.models import Role
from apps.core.services import set_membership_areas
from apps.core.suppression import Cell
from apps.participants.selectors import Breakdown, participant_counts_for_user
from tests.factories import (
    AdminAreaFactory,
    CohortFactory,
    HouseholdFactory,
    ParticipantFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)


def chain_below(top):
    """Areas from `top` down to the programme's lowest level; returns (second level, lowest)."""
    area, second = top, None
    for _ in top.programme.admin_level_names[1:]:
        area = AdminAreaFactory.child_of(area)
        second = second or area
    return second, area


@pytest.fixture
def setup(programme):
    """North: 7 participants in cohort A. South: 2 participants in cohort B."""
    north = AdminAreaFactory(programme=programme, name="North")
    south = AdminAreaFactory(programme=programme, name="South")
    _, north_village = chain_below(north)
    south_second, south_village = chain_below(south)
    cohort_a = CohortFactory(programme=programme, name="A")
    cohort_b = CohortFactory(programme=programme, name="B")
    for village, cohort, n in ((north_village, cohort_a, 7), (south_village, cohort_b, 2)):
        for _ in range(n):
            household = HouseholdFactory(programme=programme, area=village)
            ParticipantFactory(household=household, cohort=cohort)
    return programme, south_second


def user_with(programme, role):
    return ProgrammeMembershipFactory(programme=programme, role=role).user


def as_dict(table):
    return {cell.label: cell.value for cell in table.rows}


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER])
def test_programme_staff_get_exact_counts_by_top_area(setup, role):
    programme, _ = setup
    table = participant_counts_for_user(user_with(programme, role), programme, by="top_area")
    assert as_dict(table) == {"North": 7, "South": 2}
    assert table.total == 9
    assert not any(cell.suppressed for cell in table.rows)


@pytest.mark.parametrize(
    ("by", "small", "large"), [("top_area", "South", "North"), ("cohort", "B", "A")]
)
def test_government_viewer_gets_small_groups_suppressed(setup, by, small, large):
    programme, _ = setup
    table = participant_counts_for_user(
        user_with(programme, Role.GOVERNMENT_VIEWER), programme, by=by
    )
    cells = {cell.label: cell for cell in table.rows}
    assert cells[small] == Cell(label=small, value=None, suppressed=True)
    # Secondary suppression: otherwise the small group would be total minus the large one.
    assert cells[large].suppressed
    assert table.total == 9


def test_government_viewer_sees_groups_of_five_or_more(setup):
    programme, _ = setup
    table = participant_counts_for_user(
        user_with(programme, Role.GOVERNMENT_VIEWER), programme, by=Breakdown.SEX
    )
    assert as_dict(table) == {"female": 9}


def test_counts_by_status(setup):
    programme, _ = setup
    table = participant_counts_for_user(
        user_with(programme, Role.PROGRAMME_ADMIN), programme, by=Breakdown.STATUS
    )
    assert as_dict(table) == {"enrolled": 9}


def test_field_mentor_counts_are_limited_to_assigned_areas(setup):
    programme, south_second = setup
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.FIELD_MENTOR)
    set_membership_areas(membership, [south_second])
    table = participant_counts_for_user(membership.user, programme, by="top_area")
    assert as_dict(table) == {"South": 2}  # exact: mentors already see names in their areas


def test_user_without_membership_cannot_read_counts(setup):
    programme, _ = setup
    with pytest.raises(PermissionDenied):
        participant_counts_for_user(UserFactory(), programme, by="cohort")


def test_unknown_breakdown_is_rejected(setup):
    programme, _ = setup
    with pytest.raises(ValueError):
        participant_counts_for_user(
            user_with(programme, Role.PROGRAMME_ADMIN), programme, by="first_name"
        )


def test_counts_use_a_bounded_number_of_queries(setup, django_assert_max_num_queries):
    programme, _ = setup
    user = user_with(programme, Role.GOVERNMENT_VIEWER)
    with django_assert_max_num_queries(2):
        participant_counts_for_user(user, programme, by="top_area")


def test_permission_is_checked_before_the_breakdown_name(setup):
    programme, _ = setup
    with pytest.raises(PermissionDenied):
        participant_counts_for_user(UserFactory(), programme, by="first_name")
