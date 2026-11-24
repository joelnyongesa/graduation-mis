"""Exit and anonymisation, and consent withdrawal (SPEC.md §8.7, §8.8)."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.core.models import Role
from apps.monitoring.models import OutcomeSurvey
from apps.participants.models import ConsentRecord, ParticipantIdentity, ParticipantStatus
from apps.participants.services import ANONYMISED, anonymise_participant, withdraw_consent
from tests.factories import (
    ConsentRecordFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeMembershipFactory,
)
from tests.monitoring.factories import OutcomeSurveyFactory


@pytest.fixture
def participant(programme):
    participant = ParticipantFactory(household__programme=programme)
    ParticipantIdentityFactory(participant=participant)
    return participant


def staff(participant, role=Role.ME_OFFICER):
    return ProgrammeMembershipFactory(programme=participant.household.programme, role=role).user


def test_anonymise_removes_names_and_identity_and_keeps_statistics(participant):
    OutcomeSurveyFactory(household=participant.household)

    result = anonymise_participant(participant, "moved_away", by=staff(participant))

    assert result.first_name == ANONYMISED and result.last_name == ANONYMISED
    assert result.status == ParticipantStatus.EXITED
    assert result.exit_reason == "moved_away"
    assert result.anonymised_at is not None
    assert not ParticipantIdentity.objects.filter(participant=participant).exists()
    assert OutcomeSurvey.objects.filter(household=participant.household).exists()
    assert result.year_of_birth == participant.year_of_birth


def test_anonymising_twice_is_refused(participant):
    user = staff(participant)
    anonymise_participant(participant, "moved_away", by=user)

    with pytest.raises(ValidationError):
        anonymise_participant(participant, "moved_away", by=user)


def test_unknown_exit_reason_is_refused(participant):
    with pytest.raises(ValueError):
        anonymise_participant(participant, "bored", by=staff(participant))


@pytest.mark.parametrize("role", [Role.FIELD_MENTOR, Role.GOVERNMENT_VIEWER])
def test_roles_that_cannot_enrol_cannot_anonymise(participant, role):
    with pytest.raises(PermissionDenied):
        anonymise_participant(participant, "moved_away", by=staff(participant, role))


def test_withdrawal_sets_withdrawn_at_then_anonymises(participant):
    ConsentRecordFactory(participant=participant)

    result = withdraw_consent(participant, by=staff(participant))

    assert ConsentRecord.objects.get(participant=participant).withdrawn_at is not None
    assert result.exit_reason == "consent_withdrawn"
    assert result.anonymised_at is not None


def test_withdrawal_without_consent_is_refused(participant):
    with pytest.raises(ValidationError):
        withdraw_consent(participant, by=staff(participant))
