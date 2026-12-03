import pytest
from django.db import OperationalError
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_healthz_reports_ok_with_version_and_needs_no_login(client):
    response = client.get(reverse("healthz"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "version": "test"}
    assert "no-cache" in response["Cache-Control"]


def test_healthz_returns_503_when_database_is_unreachable(client, monkeypatch):
    def broken_cursor(*args, **kwargs):
        raise OperationalError("connection refused")

    monkeypatch.setattr("apps.core.views.connection.cursor", broken_cursor)

    response = client.get(reverse("healthz"))

    assert response.status_code == 503
    assert response.json() == {"status": "error", "db": "error", "version": "test"}


def test_health_serves_the_same_check_for_cloud_run(client):
    response = client.get(reverse("health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "version": "test"}


def test_healthz_accepts_head(client):
    assert client.head(reverse("healthz")).status_code == 200


def test_healthz_rejects_post(client):
    assert client.post(reverse("healthz")).status_code == 405
