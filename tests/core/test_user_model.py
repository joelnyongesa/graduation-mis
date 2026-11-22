import pytest
from django.contrib.auth import authenticate
from django.db import IntegrityError, transaction

from apps.core.models import User
from tests.factories import DEFAULT_TEST_PASSWORD, UserFactory

pytestmark = pytest.mark.django_db


def test_create_user_uses_email_as_username_and_lowercases_it():
    user = User.objects.create_user(email="  Amina.W@Example.ORG ", password="pw-123456789")

    assert user.email == "amina.w@example.org"
    assert user.get_username() == "amina.w@example.org"
    assert user.check_password("pw-123456789")
    assert not user.is_staff
    assert not user.is_superuser
    assert user.is_active


def test_create_user_without_email_is_rejected():
    with pytest.raises(ValueError, match="email"):
        User.objects.create_user(email="", password="pw-123456789")


def test_create_user_without_password_has_unusable_password():
    user = User.objects.create_user(email="no-password@example.org")

    assert not user.has_usable_password()


def test_create_superuser_sets_staff_and_superuser_flags():
    user = User.objects.create_superuser(email="root@example.org", password="pw-123456789")

    assert user.is_staff
    assert user.is_superuser


@pytest.mark.parametrize("flag", ["is_staff", "is_superuser"])
def test_create_superuser_rejects_false_flags(flag):
    with pytest.raises(ValueError, match=flag):
        User.objects.create_superuser(
            email="root@example.org", password="pw-123456789", **{flag: False}
        )


def test_primary_key_is_uuid_and_timestamps_are_set():
    user = UserFactory()

    assert user.pk.version == 4
    assert user.created_at is not None
    assert user.updated_at >= user.created_at


def test_email_uniqueness_ignores_case_at_database_level():
    UserFactory(email="dup@example.org")

    # Bypass the manager's normalisation to prove the DB constraint itself rejects it.
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(email="DUP@example.org")])


def test_exact_duplicate_email_is_rejected():
    UserFactory(email="same@example.org")

    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.bulk_create([User(email="same@example.org")])


def test_login_works_with_email_in_any_case():
    UserFactory(email="mentor@example.org")

    user = authenticate(username="MENTOR@Example.org", password=DEFAULT_TEST_PASSWORD)

    assert user is not None
    assert user.email == "mentor@example.org"


def test_login_fails_with_wrong_password():
    UserFactory(email="mentor@example.org")

    assert authenticate(username="mentor@example.org", password="wrong") is None


def test_inactive_user_cannot_log_in():
    UserFactory(email="gone@example.org", is_active=False)

    assert authenticate(username="gone@example.org", password=DEFAULT_TEST_PASSWORD) is None


def test_clean_normalises_email():
    user = User(email=" Field.Mentor@EXAMPLE.org ")

    user.clean()

    assert user.email == "field.mentor@example.org"
