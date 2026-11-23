"""ProgrammeMembership: constraints and area rules (SPEC.md §6.1, §7)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from apps.core.models import Role, User
from apps.core.services import set_membership_areas
from tests.factories import AdminAreaFactory, ProgrammeMembershipFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_user_can_have_only_one_membership_per_programme():
    membership = ProgrammeMembershipFactory()
    with pytest.raises(IntegrityError), transaction.atomic():
        ProgrammeMembershipFactory(user=membership.user, programme=membership.programme)


def test_user_can_belong_to_several_programmes():
    membership = ProgrammeMembershipFactory()
    ProgrammeMembershipFactory(user=membership.user)


def test_role_must_be_a_known_role():
    with pytest.raises(IntegrityError), transaction.atomic():
        ProgrammeMembershipFactory(role="superhero")


def test_field_mentor_gets_areas_in_their_programme(programme):
    area = AdminAreaFactory(programme=programme)
    membership = ProgrammeMembershipFactory(programme=programme, role=Role.FIELD_MENTOR)

    set_membership_areas(membership, [area])

    assert list(membership.areas.all()) == [area]


def test_field_mentor_must_have_at_least_one_area():
    membership = ProgrammeMembershipFactory(role=Role.FIELD_MENTOR)

    with pytest.raises(ValidationError, match="at least one area"):
        set_membership_areas(membership, [])


def test_membership_cannot_get_areas_from_another_programme():
    membership = ProgrammeMembershipFactory(role=Role.FIELD_MENTOR)
    foreign_area = AdminAreaFactory()

    with pytest.raises(ValidationError, match="belong to the membership's programme"):
        set_membership_areas(membership, [foreign_area])

    assert not membership.areas.exists()


@pytest.mark.parametrize("role", [r for r in Role if r != Role.FIELD_MENTOR])
def test_other_roles_need_no_areas(role):
    set_membership_areas(ProgrammeMembershipFactory(role=role), [])


@pytest.fixture
def admin_client_logged_in(client):
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    return client


def test_membership_admin_rejects_field_mentor_without_areas(admin_client_logged_in, programme):
    user = UserFactory()
    response = admin_client_logged_in.post(
        reverse("admin:core_programmemembership_add"),
        {"user": user.pk, "programme": programme.pk, "role": Role.FIELD_MENTOR},
    )

    assert response.status_code == 200
    assert "at least one area" in response.content.decode()
    assert not user.memberships.exists()


def test_membership_admin_rejects_area_from_another_programme(admin_client_logged_in, programme):
    user = UserFactory()
    response = admin_client_logged_in.post(
        reverse("admin:core_programmemembership_add"),
        {
            "user": user.pk,
            "programme": programme.pk,
            "role": Role.FIELD_MENTOR,
            "areas": [AdminAreaFactory().pk],
        },
    )

    assert response.status_code == 200
    assert "belong to the membership" in response.content.decode()
    assert not user.memberships.exists()


def test_membership_admin_saves_field_mentor_with_area(admin_client_logged_in, programme):
    user = UserFactory()
    area = AdminAreaFactory(programme=programme)
    response = admin_client_logged_in.post(
        reverse("admin:core_programmemembership_add"),
        {"user": user.pk, "programme": programme.pk, "role": Role.FIELD_MENTOR, "areas": [area.pk]},
    )

    assert response.status_code == 302
    assert list(user.memberships.get().areas.all()) == [area]
