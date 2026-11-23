import pytest
from django.urls import reverse

from apps.core.models import Programme, User
from tests.factories import AdminAreaFactory, ProgrammeFactory, UserFactory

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


@pytest.mark.parametrize("view", ["admin:core_programme_changelist", "admin:core_programme_add"])
def test_programme_admin_pages_load(admin_client_logged_in, view):
    assert admin_client_logged_in.get(reverse(view)).status_code == 200


def test_programme_admin_shows_error_for_invalid_eligibility_questions(admin_client_logged_in):
    response = admin_client_logged_in.post(
        reverse("admin:core_programme_add"),
        {
            "name": "Bad config",
            "code": "BAD-GRAD",
            "code_prefix": "BAD",
            "country_code": "KE",
            "currency": "KES",
            "timezone": "Africa/Nairobi",
            "admin_level_names": "County,Village",
            "eligibility_questions": '{"questions": []}',
            "is_active": "on",
        },
    )

    assert response.status_code == 200  # form redisplayed, nothing saved
    assert "questions: must be a list of 1 to 30 questions" in response.content.decode()
    assert not Programme.objects.filter(code="BAD-GRAD").exists()


def test_admin_area_changelist_query_count_does_not_grow_with_rows(
    admin_client_logged_in, django_assert_max_num_queries
):
    programme = ProgrammeFactory()
    for _ in range(5):
        AdminAreaFactory.lowest_level_in(programme)

    with django_assert_max_num_queries(10):
        response = admin_client_logged_in.get(reverse("admin:core_adminarea_changelist"))

    assert response.status_code == 200
