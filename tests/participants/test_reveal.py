"""Revealing a national ID or phone in full: few roles may, and it is always audit-logged."""

import logging

import pytest
from auditlog.models import LogEntry
from django.core.exceptions import PermissionDenied, ValidationError

from apps.core.models import Role
from apps.participants.services import (
    REVEAL_EVENT,
    IdentityField,
    RevealReason,
    reveal_identity,
)
from tests.factories import (
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)

NATIONAL_ID = "87654321"
PHONE = "+254700111222"


@pytest.fixture
def participant(programme):
    participant = ParticipantFactory(household__programme=programme)
    ParticipantIdentityFactory(participant=participant, national_id=NATIONAL_ID, phone_number=PHONE)
    return participant


def member(participant, role):
    return ProgrammeMembershipFactory(programme=participant.household.programme, role=role).user


def access_entries():
    return LogEntry.objects.filter(action=LogEntry.Action.ACCESS)


@pytest.mark.parametrize("role", [Role.PROGRAMME_ADMIN, Role.ME_OFFICER])
@pytest.mark.parametrize(
    ("field", "expected"),
    [(IdentityField.NATIONAL_ID, NATIONAL_ID), (IdentityField.PHONE_NUMBER, PHONE)],
)
def test_admin_and_me_officer_can_reveal_identity_fields(participant, role, field, expected):
    user = member(participant, role)
    assert reveal_identity(user=user, participant=participant, field=field) == expected


def test_reveal_writes_one_access_entry_naming_user_record_and_field(participant):
    user = member(participant, Role.ME_OFFICER)
    reveal_identity(user=user, participant=participant, field=IdentityField.NATIONAL_ID)
    entry = access_entries().get()
    assert entry.actor == user
    assert entry.object_pk == str(participant.pk)
    assert entry.object_repr == participant.code
    assert entry.additional_data == {"event": REVEAL_EVENT, "field": "national_id", "reason": ""}


def test_reveal_records_the_reason_given(participant):
    user = member(participant, Role.ME_OFFICER)

    reveal_identity(
        user=user,
        participant=participant,
        field=IdentityField.NATIONAL_ID,
        reason=RevealReason.VERIFY_DISBURSEMENT,
    )

    assert access_entries().get().additional_data["reason"] == "verify_disbursement"


def test_reveal_refuses_an_unknown_reason_and_logs_nothing(participant):
    user = member(participant, Role.ME_OFFICER)

    with pytest.raises(ValueError):
        reveal_identity(
            user=user, participant=participant, field=IdentityField.NATIONAL_ID, reason="curious"
        )

    assert not access_entries().exists()


def test_reveal_audit_entry_never_contains_the_value(participant):
    user = member(participant, Role.PROGRAMME_ADMIN)
    reveal_identity(user=user, participant=participant, field=IdentityField.NATIONAL_ID)
    reveal_identity(user=user, participant=participant, field=IdentityField.PHONE_NUMBER)
    for entry in access_entries():
        stored = " ".join(
            str(v)
            for v in (
                entry.changes,
                entry.additional_data,
                entry.serialized_data,
                entry.object_repr,
            )
        )
        assert NATIONAL_ID not in stored
        assert PHONE not in stored


@pytest.mark.parametrize("role", [Role.FIELD_MENTOR, Role.GOVERNMENT_VIEWER])
def test_field_mentor_and_government_viewer_cannot_reveal_identity(participant, role):
    with pytest.raises(PermissionDenied):
        reveal_identity(
            user=member(participant, role), participant=participant, field=IdentityField.NATIONAL_ID
        )
    assert not access_entries().exists()


def test_user_without_membership_cannot_reveal_identity(participant):
    with pytest.raises(PermissionDenied):
        reveal_identity(
            user=UserFactory(), participant=participant, field=IdentityField.NATIONAL_ID
        )
    assert not access_entries().exists()


def test_admin_of_another_programme_cannot_reveal_identity(participant):
    outsider = ProgrammeMembershipFactory(role=Role.PROGRAMME_ADMIN).user
    with pytest.raises(PermissionDenied):
        reveal_identity(user=outsider, participant=participant, field=IdentityField.PHONE_NUMBER)
    assert not access_entries().exists()


def test_inactive_user_cannot_reveal_identity(participant):
    user = member(participant, Role.PROGRAMME_ADMIN)
    user.is_active = False
    user.save()
    with pytest.raises(PermissionDenied):
        reveal_identity(user=user, participant=participant, field=IdentityField.NATIONAL_ID)


def test_reveal_without_identity_record_is_refused_and_not_logged(programme):
    participant = ParticipantFactory(household__programme=programme)
    user = member(participant, Role.PROGRAMME_ADMIN)
    with pytest.raises(ValidationError):
        reveal_identity(user=user, participant=participant, field=IdentityField.NATIONAL_ID)
    assert not access_entries().exists()


def test_reveal_rejects_an_unknown_field_name(participant):
    user = member(participant, Role.PROGRAMME_ADMIN)
    with pytest.raises(ValueError):
        reveal_identity(user=user, participant=participant, field="first_name")
    assert not access_entries().exists()


def test_reveal_logs_the_code_but_never_the_value(participant, caplog):
    user = member(participant, Role.ME_OFFICER)
    with caplog.at_level(logging.INFO, logger="apps.participants"):
        reveal_identity(user=user, participant=participant, field=IdentityField.PHONE_NUMBER)
    assert participant.code in caplog.text
    assert PHONE not in caplog.text
    assert NATIONAL_ID not in caplog.text


def test_reveal_uses_a_bounded_number_of_queries(participant, django_assert_max_num_queries):
    user = member(participant, Role.ME_OFFICER)
    with django_assert_max_num_queries(7):
        reveal_identity(user=user, participant=participant, field=IdentityField.NATIONAL_ID)
