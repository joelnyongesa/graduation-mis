"""The capability matrix of SPEC.md §7, and deny-by-default rules (ADR 0010).

The expected table below is written out by hand from §7 on purpose: it must not be built from
`apps.core.permissions`, or the test would only check the code against itself.
"""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied

from apps.core.models import Programme, Role, User
from apps.core.permissions import (
    AGGREGATE_ONLY_ROLES,
    AREA_SCOPED_ROLES,
    Capability,
    get_membership,
    has_capability,
    require,
)
from tests.factories import ProgrammeMembershipFactory, UserFactory

ADMIN = "programme_admin"
ME = "me_officer"
MENTOR = "field_mentor"
VIEWER = "government_viewer"

# capability -> roles that have it. Every role not listed must be denied (each ❌ in §7).
# "Own areas" and "aggregates only" are granted here; selectors apply the limit (ADR 0010).
EXPECTED: dict[str, set[str]] = {
    "edit_programme_config": {ADMIN},
    "manage_memberships": {ADMIN},
    "view_participant_names": {ADMIN, ME, MENTOR},
    "view_identity_masked": {ADMIN, ME},
    "reveal_identity": {ADMIN, ME},
    "enrol_participant": {ADMIN, ME},
    "record_mentor_visit": {MENTOR},
    "record_disbursement": {ADMIN, ME},
    "view_dashboard": {ADMIN, ME, MENTOR, VIEWER},
    "export_csv": {ADMIN, ME},
    "export_aggregates": {ADMIN, ME, VIEWER},
    "read_api": {ADMIN, ME},
    "graduate_household": {ADMIN, ME},  # added by ADR 0012
}

CELLS = [(cap, role) for cap in sorted(EXPECTED) for role in (ADMIN, ME, MENTOR, VIEWER)]


def test_every_capability_has_an_expected_row():
    assert {c.value for c in Capability} == set(EXPECTED)


def test_every_role_is_covered():
    assert {r.value for r in Role} == {ADMIN, ME, MENTOR, VIEWER}


@pytest.mark.django_db
@pytest.mark.parametrize(("capability", "role"), CELLS)
def test_capability_matrix_matches_spec_md_section_7(capability, role):
    membership = ProgrammeMembershipFactory(role=role)
    allowed = has_capability(membership.user, membership.programme, Capability(capability))
    assert allowed is (role in EXPECTED[capability])


def test_field_mentor_is_the_only_area_scoped_role():
    assert {r.value for r in AREA_SCOPED_ROLES} == {MENTOR}


def test_government_viewer_is_the_only_aggregate_only_role():
    assert {r.value for r in AGGREGATE_ONLY_ROLES} == {VIEWER}


@pytest.mark.parametrize("capability", list(Capability))
def test_anonymous_user_is_denied_everything(capability, programme):
    assert has_capability(AnonymousUser(), programme, capability) is False


@pytest.mark.parametrize("capability", list(Capability))
def test_user_without_membership_is_denied_everything(capability, programme):
    assert has_capability(UserFactory(), programme, capability) is False


@pytest.mark.parametrize("capability", list(Capability))
def test_superuser_without_membership_is_denied_everything(capability, programme):
    superuser = UserFactory(is_superuser=True, is_staff=True)
    assert has_capability(superuser, programme, capability) is False


def test_inactive_user_is_denied(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.PROGRAMME_ADMIN)
    membership.user.is_active = False
    membership.user.save()
    assert get_membership(membership.user, programme) is None
    assert has_capability(membership.user, programme, Capability.VIEW_DASHBOARD) is False


def test_membership_in_an_inactive_programme_is_denied(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.PROGRAMME_ADMIN)
    programme.is_active = False
    programme.save()
    assert get_membership(membership.user, programme) is None
    assert has_capability(membership.user, programme, Capability.VIEW_DASHBOARD) is False


def test_membership_in_another_programme_gives_nothing(programme):
    membership = ProgrammeMembershipFactory(role=Role.PROGRAMME_ADMIN)  # a different programme
    assert get_membership(membership.user, programme) is None
    assert has_capability(membership.user, programme, Capability.EDIT_PROGRAMME_CONFIG) is False


def test_get_membership_returns_the_users_membership(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.ME_OFFICER)
    assert get_membership(membership.user, programme) == membership


def test_require_returns_the_membership_when_allowed(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.ME_OFFICER)
    assert require(membership.user, programme, Capability.ENROL_PARTICIPANT) == membership


def test_require_raises_permission_denied_when_not_allowed(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.GOVERNMENT_VIEWER)
    with pytest.raises(PermissionDenied):
        require(membership.user, programme, Capability.VIEW_PARTICIPANT_NAMES)


def test_require_raises_for_user_without_membership(programme):
    with pytest.raises(PermissionDenied):
        require(UserFactory(), programme, Capability.VIEW_DASHBOARD)


def test_role_change_takes_effect_immediately(programme):
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.ME_OFFICER)
    assert has_capability(membership.user, programme, Capability.ENROL_PARTICIPANT)
    membership.role = Role.GOVERNMENT_VIEWER
    membership.save()
    assert not has_capability(membership.user, programme, Capability.ENROL_PARTICIPANT)


@pytest.mark.django_db
def test_has_capability_uses_one_query(django_assert_num_queries):
    membership = ProgrammeMembershipFactory(role=Role.ME_OFFICER)
    user = User.objects.get(pk=membership.user_id)
    programme = Programme.objects.get(pk=membership.programme_id)
    with django_assert_num_queries(1):
        has_capability(user, programme, Capability.READ_API)
