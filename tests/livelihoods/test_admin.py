"""Livelihoods admin screens."""

import pytest
from django.urls import reverse

from apps.core.models import User
from apps.livelihoods.models import BusinessStatus
from tests.livelihoods.factories import (
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsEntryFactory,
    SavingsGroupMembershipFactory,
)

pytestmark = pytest.mark.django_db

MODELS = ["business", "disbursement", "savingsgroup", "savingsgroupmembership", "savingsentry"]


@pytest.fixture
def admin_client_logged_in(client):
    client.force_login(User.objects.create_superuser("root@example.org", "pw-123456789"))
    return client


def make_rows(programme, count=5):
    for _ in range(count):
        ownership = BusinessOwnerFactory(business__programme=programme)
        DisbursementFactory(business=ownership.business)
        membership = SavingsGroupMembershipFactory(group__programme=programme)
        SavingsEntryFactory(group=membership.group, member=membership.participant)


@pytest.mark.parametrize("model", MODELS)
def test_changelist_query_count_does_not_grow_with_rows(
    admin_client_logged_in, programme, django_assert_max_num_queries, model
):
    make_rows(programme)

    with django_assert_max_num_queries(12):
        response = admin_client_logged_in.get(reverse(f"admin:livelihoods_{model}_changelist"))

    assert response.status_code == 200


@pytest.mark.parametrize("model", MODELS)
def test_livelihoods_records_cannot_be_added_in_the_admin(admin_client_logged_in, model):
    response = admin_client_logged_in.get(reverse(f"admin:livelihoods_{model}_add"))

    assert response.status_code == 403


def test_business_cannot_be_deleted_in_the_admin(admin_client_logged_in):
    business = BusinessOwnerFactory().business

    response = admin_client_logged_in.get(
        reverse("admin:livelihoods_business_delete", args=[business.pk])
    )

    assert response.status_code == 403


def test_business_admin_changes_only_name_and_status(admin_client_logged_in):
    business = BusinessOwnerFactory().business
    original_type = business.type

    response = admin_client_logged_in.post(
        reverse("admin:livelihoods_business_change", args=[business.pk]),
        {
            "name": "Renamed stall",
            "status": BusinessStatus.STRUGGLING,
            "type": "livestock",
            "ownerships-TOTAL_FORMS": "1",
            "ownerships-INITIAL_FORMS": "1",
            "ownerships-MIN_NUM_FORMS": "0",
            "ownerships-MAX_NUM_FORMS": "1000",
            "ownerships-0-id": business.ownerships.get().pk,
            "ownerships-0-business": business.pk,
        },
    )

    assert response.status_code == 302
    business.refresh_from_db()
    assert business.name == "Renamed stall"
    assert business.status == BusinessStatus.STRUGGLING
    assert business.type == original_type


def test_disbursement_cannot_be_changed_in_the_admin(admin_client_logged_in):
    disbursement = DisbursementFactory()

    response = admin_client_logged_in.post(
        reverse("admin:livelihoods_disbursement_change", args=[disbursement.pk]),
        {"amount": "1.00"},
    )

    assert response.status_code == 403


def test_business_search_does_not_match_owner_names(admin_client_logged_in):
    BusinessOwnerFactory(participant__first_name="Uniquename")

    response = admin_client_logged_in.get(
        reverse("admin:livelihoods_business_changelist"), {"q": "Uniquename"}
    )

    assert "0 results" in response.content.decode()
