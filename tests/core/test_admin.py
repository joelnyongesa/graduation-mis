import pytest
from django.urls import reverse

from apps.core.models import User
from tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client_logged_in(client):
    admin = User.objects.create_superuser(email="admin@example.org", password="pw-123456789")
    client.force_login(admin)
    return client


def test_admin_login_page_loads(client):
    assert client.get(reverse("admin:login")).status_code == 200


def test_anonymous_user_is_redirected_from_admin(client):
    response = client.get(reverse("admin:core_user_changelist"))

    assert response.status_code == 302
    assert reverse("admin:login") in response["Location"]


def test_non_staff_user_cannot_use_admin(client):
    client.force_login(UserFactory())

    response = client.get(reverse("admin:core_user_changelist"))

    assert response.status_code == 302


@pytest.mark.parametrize("view", ["admin:core_user_changelist", "admin:core_user_add"])
def test_user_admin_pages_load(admin_client_logged_in, view):
    assert admin_client_logged_in.get(reverse(view)).status_code == 200


def test_user_change_page_loads(admin_client_logged_in):
    user = UserFactory()

    response = admin_client_logged_in.get(reverse("admin:core_user_change", args=[user.pk]))

    assert response.status_code == 200


def test_admin_add_user_lowercases_email(admin_client_logged_in):
    response = admin_client_logged_in.post(
        reverse("admin:core_user_add"),
        {
            "email": "New.Person@Example.org",
            "full_name": "New Person",
            "usable_password": "true",
            "password1": "a-long-unique-pass-9081",
            "password2": "a-long-unique-pass-9081",
        },
    )

    assert response.status_code == 302, response.context["adminform"].form.errors
    assert User.objects.filter(email="new.person@example.org").exists()
