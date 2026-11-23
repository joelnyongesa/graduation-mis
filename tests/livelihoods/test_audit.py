"""Every livelihoods model is audit-logged (SPEC.md §6, §8.6)."""

from decimal import Decimal

import pytest
from auditlog.models import LogEntry
from auditlog.registry import auditlog

from apps.livelihoods.models import (
    Business,
    BusinessOwner,
    Disbursement,
    SavingsEntry,
    SavingsGroup,
    SavingsGroupMembership,
)
from tests.livelihoods.factories import DisbursementFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "model",
    [Business, BusinessOwner, Disbursement, SavingsGroup, SavingsGroupMembership, SavingsEntry],
)
def test_livelihoods_models_are_registered_with_auditlog(model):
    assert auditlog.contains(model)


def test_disbursement_change_is_audit_logged():
    disbursement = DisbursementFactory(amount=Decimal("100.00"))
    disbursement.amount = Decimal("150.00")
    disbursement.save()

    entries = list(LogEntry.objects.get_for_object(disbursement))

    assert len(entries) == 2
    assert entries[0].changes_dict["amount"] == ["100.00", "150.00"]
