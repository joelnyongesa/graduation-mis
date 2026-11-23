"""Monitoring models are audit-logged (SPEC.md §6, §8.6)."""

from decimal import Decimal

import pytest
from auditlog.models import LogEntry
from auditlog.registry import auditlog

from apps.monitoring.models import GraduationCriterion, OutcomeSurvey
from tests.monitoring.factories import GraduationCriterionFactory

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("model", [OutcomeSurvey, GraduationCriterion])
def test_monitoring_models_are_registered_with_auditlog(model):
    assert auditlog.contains(model)


def test_changing_a_graduation_criterion_is_audit_logged():
    criterion = GraduationCriterionFactory(value=Decimal("3000.00"))
    criterion.value = Decimal("3500.00")
    criterion.save()

    entries = list(LogEntry.objects.get_for_object(criterion))

    assert len(entries) == 2
    assert entries[0].changes_dict["value"] == ["3000.00", "3500.00"]
