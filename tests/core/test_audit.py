"""Every model is registered with django-auditlog (SPEC.md §6)."""

import pytest
from auditlog.models import LogEntry
from auditlog.registry import auditlog
from django.apps import apps

# Models from our own apps that are deliberately not audit-logged, with the reason.
NOT_AUDITED: dict[str, str] = {
    "core.CodeSequence": "a counter; each increment is implied by the audited record (ADR 0009)",
    "kobo.RawSubmission": "it is itself a log of inbound payloads (SPEC.md §6, ADR 0014)",
}


def our_models():
    return [
        m
        for m in apps.get_models()
        if m.__module__.startswith("apps.") and m._meta.label not in NOT_AUDITED
    ]


@pytest.mark.parametrize("model", our_models(), ids=lambda m: m._meta.label)
def test_every_project_model_is_audit_logged(model):
    assert auditlog.contains(model)


@pytest.mark.django_db
def test_user_audit_entry_does_not_contain_password_hash(django_user_model):
    user = django_user_model.objects.create_user("audit@example.org", "a-long-password-1")
    user.set_password("another-long-password-2")
    user.save()

    entries = LogEntry.objects.get_for_object(user)
    assert entries.exists()
    for entry in entries:
        assert "password" not in (entry.changes_dict or {})
