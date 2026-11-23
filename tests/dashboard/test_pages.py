"""Dashboard pages: content, HTMX partials, charts, suppression, query counts, sign-in, theme."""

from decimal import Decimal

import pytest
from django.test import Client, override_settings
from django.urls import reverse

from apps.core.models import Role
from apps.dashboard.selectors import _cohort_row
from apps.integrations.kobo.models import RawSubmission, SubmissionStatus, Target
from tests.dashboard.conftest import build_side
from tests.integrations.kobo.conftest import make_form

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world, *args):
    return reverse(f"dashboard:{name}", args=[world.programme.code, *args])


# --- overview


def test_overview_shows_the_four_figures_and_cohort_table(world):
    body = world.client(ME).get(url("overview", world)).content.decode()

    assert "Participants enrolled" in body
    assert f"{world.programme.currency} 30,000.00" in body  # two disbursements of 15,000
    assert "Graduation rate per cohort" in body


def test_cohort_row_hides_small_groups_and_their_complements():
    assert _cohort_row("A", 3, 1, aggregate_only=True).participants.value is None
    row = _cohort_row("B", 20, 17, aggregate_only=True)  # 3 did not graduate
    assert row.graduated.value is None
    assert row.rate is None
    assert _cohort_row("C", 20, 10, aggregate_only=True).rate == Decimal("50.0")
    assert _cohort_row("D", 3, 1, aggregate_only=False).rate == Decimal("33.3")


def test_charts_return_json_with_nulls_for_suppressed_values(world):
    status = world.client(VIEWER).get(url("chart-status", world)).json()
    graduation = world.client(ME).get(url("chart-graduation", world)).json()

    assert status["values"] == [None]  # two enrolled participants: "<5"
    assert len(graduation["labels"]) == len(graduation["values"]) >= 1


def test_government_viewer_money_totals_are_hidden_for_a_tiny_scope(world):
    from apps.dashboard.selectors import overview_for_user

    overview = overview_for_user(world.users[VIEWER], world.programme)

    assert overview.savings_total is None
    assert overview.disbursed_total is None


def test_exports_are_listed_only_for_roles_that_may_use_them(world):
    admin = world.client(ADMIN).get(url("overview", world)).content.decode()
    viewer = world.client(VIEWER).get(url("overview", world)).content.decode()
    mentor = world.client(MENTOR).get(url("overview", world)).content.decode()

    assert "households.csv" in admin
    assert "households.csv" not in viewer
    assert "participants-by-area.csv" in viewer
    assert "Downloads" not in mentor


# --- lists, filters, HTMX


def test_households_filter_by_code(world):
    response = world.client(ME).get(url("households", world), {"q": world.b.household.code})

    body = response.content.decode()
    assert world.b.household.code in body
    assert world.a.household.code not in body


def test_households_filter_by_area_includes_everything_below(world):
    top = world.a.household.area
    while top.parent_id:
        top = top.parent

    body = world.client(ME).get(url("households", world), {"area": str(top.pk)}).content.decode()

    assert world.a.household.code in body
    assert world.b.household.code not in body


def test_invalid_filter_values_are_ignored(world):
    response = world.client(ME).get(url("households", world), {"area": "not-a-uuid"})

    assert response.status_code == 200
    assert world.a.household.code in response.content.decode()


def test_htmx_requests_get_only_the_table(world):
    response = world.client(ME).get(url("businesses", world), HTTP_HX_REQUEST="true")

    body = response.content.decode()
    assert "<html" not in body
    assert "<table>" in body


def test_pages_work_without_htmx(world):
    body = world.client(ME).get(url("businesses", world)).content.decode()

    assert "<html" in body
    assert world.a.business.code in body


@pytest.mark.parametrize("name", ["households", "businesses", "savings-groups"], ids=lambda n: n)
def test_list_query_count_does_not_grow_with_rows(world, name, django_assert_max_num_queries):
    for i in range(5):
        build_side(world.programme, f"9{i:07d}")
    client = world.client(ME)

    with django_assert_max_num_queries(12):
        response = client.get(url(name, world))

    assert response.status_code == 200


def test_detail_pages_render_for_admin(world):
    client = world.client(ADMIN)

    for page in [
        url("household", world, world.a.household.pk),
        url("business", world, world.a.business.pk),
        url("savings-group", world, world.a.group.pk),
    ]:
        assert client.get(page).status_code == 200, page


def test_home_redirects_to_the_only_programme(world):
    response = world.client(ME).get(reverse("dashboard:home"))

    assert response.status_code == 302
    assert response["Location"] == url("overview", world)


def test_home_lists_programmes_when_there_are_several(world):
    from tests.factories import ProgrammeMembershipFactory

    user = world.users[ME]
    other = ProgrammeMembershipFactory(user=user, role=Role.GOVERNMENT_VIEWER).programme
    client = Client()
    client.force_login(user)

    body = client.get(reverse("dashboard:home")).content.decode()

    assert world.programme.name in body
    assert other.name in body


# --- submissions support page


def test_submissions_page_lists_problems_but_not_values_and_reprocesses(world):
    form = make_form(world.programme, Target.OUTCOME_SURVEY)
    form.payload["survey/household_code"] = "MISSING-CODE"
    form.post()
    stored = RawSubmission.objects.get()
    client = world.client(ADMIN)

    page = client.get(url("submissions", world), {"status": "rejected"}).content.decode()
    world.a.household.code = "MISSING-CODE"
    world.a.household.save()
    client.post(url("submissions", world), {"submission": str(stored.pk)})

    assert "household_code" in page
    assert "4200.50" not in page  # a payload value
    stored.refresh_from_db()
    assert stored.status == SubmissionStatus.PROCESSED


def test_submissions_reprocess_with_a_bad_id_is_404(world):
    response = world.client(ADMIN).post(url("submissions", world), {"submission": "x"})

    assert response.status_code == 404


# --- sign-in and theme


def test_login_page_has_no_demo_buttons_by_default(db):
    body = Client().get(reverse("login")).content.decode()

    assert "Demo accounts" not in body


@override_settings(DEMO_MODE=True, DEMO_USER_PASSWORD="a-demo-password-123")
def test_login_page_shows_demo_buttons_in_demo_mode(db):
    body = Client().get(reverse("login")).content.decode()

    assert "Demo accounts" in body
    assert "mentor.demo@example.org" in body


def test_signing_in_leads_to_the_dashboard(world):
    user = world.users[ME]
    response = Client().post(
        reverse("login"), {"username": user.email, "password": "test-password-123"}, follow=True
    )

    assert response.redirect_chain[-1][0] == url("overview", world)


def test_theme_choice_is_remembered_in_a_cookie(db):
    response = Client().post(
        reverse("dashboard:theme"), {"theme": "dark", "next": "/accounts/login/"}
    )

    assert response.status_code == 302
    assert response["Location"] == "/accounts/login/"
    assert response.cookies["theme"].value == "dark"
    page = Client()
    page.cookies["theme"] = "dark"
    assert 'data-theme="dark"' in page.get(reverse("login")).content.decode()


def test_theme_redirect_never_leaves_the_site(db):
    response = Client().post(
        reverse("dashboard:theme"), {"theme": "dark", "next": "https://evil.example/"}
    )

    assert response["Location"] == "/"


def test_pages_load_only_vendored_assets(world):
    body = world.client(ME).get(url("overview", world)).content.decode()

    assert "cdn." not in body
    assert "/static/vendor/htmx.min.js" in body
    assert "/static/vendor/chart.umd.min.js" in body
