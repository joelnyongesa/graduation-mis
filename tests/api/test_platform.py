"""API v1 plumbing: error format, throttling, OpenAPI schema, docs, key admin and command."""

import io

import pytest
from auditlog.models import LogEntry
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.api.models import ProgrammeAPIKey
from apps.api.throttling import ClientRateThrottle
from tests.api.conftest import key_client
from tests.factories import ProgrammeFactory


def households_url():
    return reverse("api:household-list", kwargs={"version": "v1"})


def test_every_error_has_code_message_and_details(world, api):
    response = api.get(households_url())

    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message", "details"}


def test_unknown_record_is_not_found_in_error_format(world):
    url = reverse(
        "api:household-detail",
        kwargs={"version": "v1", "pk": "00000000-0000-0000-0000-000000000000"},
    )

    response = key_client(world.programme).get(url)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_client_is_throttled_after_its_rate(world, monkeypatch):
    monkeypatch.setattr(ClientRateThrottle, "THROTTLE_RATES", {"client": "2/min"})
    client = key_client(world.programme)

    statuses = [client.get(households_url()).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]
    assert client.get(households_url()).json()["error"]["code"] == "throttled"


def test_each_key_has_its_own_rate_bucket(world, monkeypatch):
    monkeypatch.setattr(ClientRateThrottle, "THROTTLE_RATES", {"client": "1/min"})
    first, second = key_client(world.programme), key_client(world.programme)

    assert first.get(households_url()).status_code == 200
    assert second.get(households_url()).status_code == 200
    assert first.get(households_url()).status_code == 429


# --- OpenAPI


def test_schema_generates_without_warnings(tmp_path, db):
    out = tmp_path / "schema.yml"

    call_command(
        "spectacular", "--api-version", "v1", "--file", str(out), "--validate", "--fail-on-warn"
    )

    schema = out.read_text()
    assert "/api/v1/participants/" in schema
    assert "first_name" not in schema
    assert "national_id" not in schema


def test_schema_and_docs_are_served(db, client):
    schema = client.get(reverse("api:schema", kwargs={"version": "v1"}))
    docs = client.get(reverse("api:docs", kwargs={"version": "v1"}))

    assert schema.status_code == 200
    assert docs.status_code == 200
    assert b"cdn.jsdelivr.net" not in docs.content
    assert b"/static/vendor/swagger-ui/swagger-ui-bundle.js" in docs.content


# --- keys


def test_create_api_key_command_prints_a_working_key(world):
    out = io.StringIO()

    call_command(
        "create_api_key", "--programme", world.programme.code, "--name", "loader", stdout=out
    )

    key = out.getvalue().strip().splitlines()[-1]
    stored = ProgrammeAPIKey.objects.get(name="loader")
    assert stored.programme == world.programme
    assert stored.hashed_key != key
    assert ProgrammeAPIKey.objects.is_valid(key)


def test_create_api_key_refuses_unknown_programme(db):
    with pytest.raises(CommandError):
        call_command("create_api_key", "--programme", "NOPE", "--name", "x", stdout=io.StringIO())


def test_key_creation_is_audited_without_the_hash(db):
    key, _ = ProgrammeAPIKey.objects.create_key(name="audited", programme=ProgrammeFactory())

    entry = LogEntry.objects.get_for_object(key).get()
    assert "hashed_key" not in entry.changes_dict
    assert key.hashed_key not in str(entry.changes)


def test_admin_hides_the_unscoped_library_key_model(db, client):
    from django.contrib.auth import get_user_model

    admin = get_user_model().objects.create_superuser("root@example.org", "pw-123456789")
    client.force_login(admin)

    assert client.get("/admin/rest_framework_api_key/apikey/").status_code == 404
    assert client.get("/admin/api/programmeapikey/").status_code == 200


def test_session_writes_need_csrf(world):
    from rest_framework.test import APIClient

    from apps.core.models import Role
    from tests.factories import ProgrammeMembershipFactory

    user = ProgrammeMembershipFactory(programme=world.programme, role=Role.PROGRAMME_ADMIN).user
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(user)

    response = client.post(f"{households_url()}?programme={world.programme.code}", {})

    assert response.status_code == 403


def test_a_view_without_declared_permissions_denies_everyone(world):
    """Deny by default: DRF's DEFAULT_PERMISSION_CLASSES is DenyAll."""
    from rest_framework.test import APIRequestFactory
    from rest_framework.views import APIView

    class Undeclared(APIView):
        versioning_class = None  # not mounted under /api/v1/

        def get(self, request, *args, **kwargs):
            raise AssertionError("must not run")

    _, key = ProgrammeAPIKey.objects.create_key(name="x", programme=world.programme)
    request = APIRequestFactory().get("/", HTTP_AUTHORIZATION=f"Api-Key {key}")

    assert Undeclared.as_view()(request).status_code == 403
