"""Personal values never reach the audit log (SPEC.md §8.6, §8.7)."""

import pytest
from auditlog.models import LogEntry

from apps.core.audit import REDACTED
from tests.factories import ParticipantIdentityFactory

pytestmark = pytest.mark.django_db


def test_audit_log_records_personal_field_changes_without_the_values():
    identity = ParticipantIdentityFactory(national_id="ID-SECRET-1", phone_number="+254711111111")
    participant = identity.participant
    participant.first_name = "Zawadi"
    participant.save()
    identity.national_id = "ID-SECRET-2"
    identity.save()

    participant_entries = list(LogEntry.objects.get_for_object(participant))
    identity_entries = list(LogEntry.objects.get_for_object(identity))
    entries = participant_entries + identity_entries

    # Creations and both updates are logged, and the updates name the changed field.
    assert len(entries) == 4
    assert participant_entries[0].changes_dict["first_name"] == [REDACTED, REDACTED]
    assert identity_entries[0].changes_dict["national_id"] == [REDACTED, REDACTED]
    logged = " ".join(f"{e.changes} {e.object_repr}" for e in entries)
    for value in ("ID-SECRET-1", "ID-SECRET-2", "+254711111111", "Zawadi", participant.last_name):
        assert value not in logged
