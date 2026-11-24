"""The app shell from the wireframes: sign-in, switcher, theme, password reset and error states."""

import pytest
from django.core import mail
from django.test import Client, override_settings
from django.urls import reverse

from apps.core.models import Role
from tests.factories import ProgrammeFactory, ProgrammeMembershipFactory, UserFactory


def test_sign_in_page_has_the_desktop_and_phone_copy(db):
    body = Client().get(reverse("login")).content.decode()

    assert "Track every household from enrolment to graduation." in body
    assert "From enrolment to graduation, one household at a time." in body
    assert reverse("password_reset") in body
    assert "Explore the demo" not in body


@override_settings(DEMO_MODE=True, DEMO_USER_PASSWORD="a-demo-password-123")
def test_demo_mode_shows_one_button_per_role(db):
    body = Client().get(reverse("login")).content.decode()

    assert "Explore the demo" in body
    for label in ["Programme Admin", "M&amp;E Officer", "Field Mentor", "Gov. Viewer"]:
        assert label in body


def test_wrong_password_shows_an_error_without_saying_which_field(db):
    user = UserFactory()

    response = Client().post(reverse("login"), {"username": user.email, "password": "nope"})

    assert "Email or password is not correct." in response.content.decode()


def test_switcher_lists_each_programme_with_role_currency_and_levels(db):
    user = UserFactory(full_name="Amina Wanjiru")
    kenya = ProgrammeFactory(short_name="Kenya")
    other = ProgrammeFactory(short_name="Kaduna, Nigeria", currency="NGN")
    ProgrammeMembershipFactory(user=user, programme=kenya, role=Role.PROGRAMME_ADMIN)
    ProgrammeMembershipFactory(user=user, programme=other, role=Role.ME_OFFICER)
    client = Client()
    client.force_login(user)

    body = client.get(reverse("dashboard:home")).content.decode()

    assert "Choose a programme" in body
    assert "Welcome back, Amina" in body
    assert "Kenya" in body and "Kaduna, Nigeria" in body
    assert "Programme Admin" in body and "M&amp;E Officer" in body
    assert "NGN" in body
    for level in kenya.admin_level_names:
        assert level in body


def test_one_programme_goes_straight_to_its_overview(db):
    membership = ProgrammeMembershipFactory(role=Role.ME_OFFICER)
    client = Client()
    client.force_login(membership.user)

    response = client.get(reverse("dashboard:home"))

    assert response["Location"] == reverse("dashboard:overview", args=[membership.programme.code])


def test_field_mentors_start_on_their_home_page(db):
    membership = ProgrammeMembershipFactory(role=Role.FIELD_MENTOR)
    client = Client()
    client.force_login(membership.user)

    response = client.get(reverse("dashboard:home"))

    assert response["Location"] == reverse(
        "dashboard:mentor-home", args=[membership.programme.code]
    )


def test_user_without_programme_sees_an_empty_state(db):
    client = Client()
    client.force_login(UserFactory())

    body = client.get(reverse("dashboard:home")).content.decode()

    assert "Ask a Programme Admin to give you access." in body


# --- theme


@pytest.mark.parametrize("theme", ["system", "light", "dark"])
def test_theme_choice_is_saved_in_a_cookie(db, theme):
    response = Client().post(
        reverse("dashboard:theme"), {"theme": theme, "next": "/accounts/login/"}
    )

    assert response["Location"] == "/accounts/login/"
    assert response.cookies["theme"].value == theme


def test_explicit_theme_is_rendered_on_first_paint(db):
    client = Client()
    client.cookies["theme"] = "dark"

    body = client.get(reverse("login")).content.decode()

    assert '<html lang="en" data-theme="dark">' in body
    assert 'aria-label="Switch to light theme"' in body


def test_system_theme_leaves_the_choice_to_the_device(db):
    body = Client().get(reverse("login")).content.decode()

    assert '<html lang="en">' in body
    assert 'aria-label="Switch to dark theme"' in body


def test_unknown_theme_is_ignored_and_redirects_stay_on_site(db):
    response = Client().post(
        reverse("dashboard:theme"), {"theme": "neon", "next": "https://evil.example/"}
    )

    assert response["Location"] == "/"
    assert "theme" not in response.cookies


# --- password reset


def test_password_reset_sends_a_link_to_a_known_email(db):
    user = UserFactory()

    response = Client().post(reverse("password_reset"), {"email": user.email})

    assert response["Location"] == reverse("password_reset_done")
    assert len(mail.outbox) == 1
    assert "/accounts/reset/" in mail.outbox[0].body


def test_password_reset_does_not_reveal_unknown_emails(db):
    response = Client().post(reverse("password_reset"), {"email": "nobody@example.org"})

    assert response["Location"] == reverse("password_reset_done")
    assert len(mail.outbox) == 0


# --- error states


@override_settings(DEBUG=False)
def test_unknown_page_uses_the_designed_404_state(db):
    response = Client().get("/no/such/page/")

    assert response.status_code == 404
    assert "This page doesn’t exist" in response.content.decode()


def test_forbidden_programme_uses_the_designed_403_state(db):
    client = Client()
    client.force_login(UserFactory())

    response = client.get(reverse("dashboard:overview", args=[ProgrammeFactory().code]))

    assert response.status_code == 403
    assert "You don’t have access to this page" in response.content.decode()


def test_server_error_page_shows_a_reference_and_no_details(rf):
    from apps.dashboard.views.errors import server_error

    response = server_error(rf.get("/"))

    body = response.content.decode()
    assert response.status_code == 500
    assert "Reference" in body
    assert "Traceback" not in body


# --- assets


def test_pages_load_only_vendored_assets(db):
    body = Client().get(reverse("login")).content.decode()

    assert "cdn." not in body and "googleapis" not in body
    assert "/static/vendor/htmx.min.js" in body
    assert "/static/vendor/fonts/inter-latin-wght-normal.woff2" in body
    assert "pico" not in body
