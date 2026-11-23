"""Who may read API v1 (SPEC.md §7 "Read API" and the API Client column, ADR 0010, 0013).

Each ❌ that applies to the API has an endpoint test here. The ❌ for write actions (enrol,
record disbursement or visit, edit config, manage users) are covered by
`test_write_methods_are_not_allowed`: v1 is read-only for every client.
"""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Role, User
from tests.api.conftest import RESOURCES, build_world, key_client
from tests.factories import ProgrammeFactory, ProgrammeMembershipFactory, UserFactory


def list_url(resource: str) -> str:
    return reverse(f"api:{resource}-list", kwargs={"version": "v1"})


def signed_in(api, programme, role):
    user = ProgrammeMembershipFactory(programme=programme, role=role).user
    api.force_login(user)
    return api


@pytest.mark.parametrize("resource", RESOURCES)
def test_api_key_reads_every_resource_of_its_programme(world, resource):
    response = key_client(world.programme).get(list_url(resource))

    assert response.status_code == 200
    assert response.json()["count"] >= 1


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER])
@pytest.mark.parametrize("resource", RESOURCES)
def test_admin_and_me_officer_read_every_resource(world, api, role, resource):
    client = signed_in(api, world.programme, role)

    response = client.get(list_url(resource), {"programme": world.programme.code})

    assert response.status_code == 200
    assert response.json()["count"] >= 1


@pytest.mark.parametrize("resource", RESOURCES)
def test_anonymous_client_gets_401(world, api, resource):
    response = api.get(list_url(resource))

    assert response.status_code == 401
    assert response["WWW-Authenticate"] == "Api-Key"
    assert response.json()["error"]["code"] == "not_authenticated"


@pytest.mark.parametrize("resource", RESOURCES)
def test_field_mentor_cannot_read_api(world, api, resource):
    client = signed_in(api, world.programme, Role.FIELD_MENTOR)

    response = client.get(list_url(resource), {"programme": world.programme.code})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "permission_denied"


@pytest.mark.parametrize("resource", RESOURCES)
def test_government_viewer_cannot_read_api(world, api, resource):
    client = signed_in(api, world.programme, Role.GOVERNMENT_VIEWER)

    response = client.get(list_url(resource), {"programme": world.programme.code})

    assert response.status_code == 403


def test_user_without_membership_cannot_read_api(world, api):
    api.force_login(UserFactory())

    response = api.get(list_url("participant"), {"programme": world.programme.code})

    assert response.status_code == 403


def test_superuser_without_membership_cannot_read_api(world, api):
    api.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))

    response = api.get(list_url("participant"), {"programme": world.programme.code})

    assert response.status_code == 403


def test_member_of_another_programme_cannot_read_this_one(world, api):
    client = signed_in(api, ProgrammeFactory(), Role.PROGRAMME_ADMIN)

    response = client.get(list_url("household"), {"programme": world.programme.code})

    assert response.status_code == 403


def test_signed_in_user_must_name_the_programme(world, api):
    client = signed_in(api, world.programme, Role.ME_OFFICER)

    response = client.get(list_url("household"))

    assert response.status_code == 400
    assert "programme" in response.json()["error"]["details"]


def test_unknown_programme_code_is_refused_like_no_access(world, api):
    client = signed_in(api, world.programme, Role.ME_OFFICER)

    response = client.get(list_url("household"), {"programme": "NOPE-GRAD"})

    assert response.status_code == 403


@pytest.mark.parametrize("resource", RESOURCES)
def test_api_key_never_sees_another_programmes_records(world, resource):
    other = build_world(ProgrammeFactory())

    theirs = ids(key_client(other.programme), resource)
    ours = ids(key_client(world.programme), resource)

    assert theirs
    assert ours
    assert theirs.isdisjoint(ours)


def ids(client, resource):
    return {row["id"] for row in client.get(list_url(resource)).json()["results"]}


def test_api_key_cannot_name_another_programme(world):
    other = ProgrammeFactory()

    response = key_client(world.programme).get(list_url("household"), {"programme": other.code})

    assert response.status_code == 403


def test_api_key_cannot_fetch_another_programmes_record_by_id(world):
    other = build_world(ProgrammeFactory())
    url = reverse("api:household-detail", kwargs={"version": "v1", "pk": world.household.pk})

    response = key_client(other.programme).get(url)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "header",
    ["Api-Key not-a-key", "Api-Key abc.def", "Api-Key "],
)
def test_invalid_api_key_gets_401(world, api, header):
    api.credentials(HTTP_AUTHORIZATION=header)

    response = api.get(list_url("household"))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"


def test_revoked_api_key_gets_401(world):
    client = key_client(world.programme, revoked=True)

    assert client.get(list_url("household")).status_code == 401


def test_expired_api_key_gets_401(world):
    client = key_client(world.programme, expiry_date=timezone.now() - dt.timedelta(minutes=1))

    assert client.get(list_url("household")).status_code == 401


def test_api_key_of_inactive_programme_gets_401(world):
    client = key_client(world.programme)
    world.programme.is_active = False
    world.programme.save()

    assert client.get(list_url("household")).status_code == 401


@pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
@pytest.mark.parametrize("resource", RESOURCES)
def test_write_methods_are_not_allowed(world, method, resource):
    """§7: API clients may not enrol, record disbursements or visits, or change configuration."""
    client = key_client(world.programme)
    list_response = getattr(client, method)(list_url(resource), {}, format="json")
    first_id = client.get(list_url(resource)).json()["results"][0]["id"]
    detail = reverse(f"api:{resource}-detail", kwargs={"version": "v1", "pk": first_id})
    detail_response = getattr(client, method)(detail, {}, format="json")

    assert list_response.status_code == 405
    assert detail_response.status_code == 405
    assert list_response.json()["error"]["code"] == "method_not_allowed"


def test_programme_admin_cannot_write_through_the_api(world, api):
    client = signed_in(api, world.programme, Role.PROGRAMME_ADMIN)

    response = client.post(
        list_url("participant") + f"?programme={world.programme.code}", {}, format="json"
    )

    assert response.status_code == 405


def test_unknown_api_version_is_404(world):
    response = key_client(world.programme).get("/api/v2/households/")

    assert response.status_code == 404


# --- programmes


def programmes_url():
    return reverse("api:programme-list", kwargs={"version": "v1"})


def test_api_key_lists_only_its_programme(world):
    ProgrammeFactory()

    response = key_client(world.programme).get(programmes_url())

    assert [p["code"] for p in response.json()["results"]] == [world.programme.code]


def test_user_lists_programmes_where_they_may_read_the_api(world, api):
    user = ProgrammeMembershipFactory(programme=world.programme, role=Role.ME_OFFICER).user
    ProgrammeMembershipFactory(user=user, role=Role.FIELD_MENTOR)  # another programme
    api.force_login(user)

    response = api.get(programmes_url())

    assert [p["code"] for p in response.json()["results"]] == [world.programme.code]


def test_government_viewer_lists_no_programmes(world, api):
    signed_in(api, world.programme, Role.GOVERNMENT_VIEWER)

    response = api.get(programmes_url())

    assert response.json()["count"] == 0


def test_anonymous_client_cannot_list_programmes(world, api):
    assert api.get(programmes_url()).status_code == 401
