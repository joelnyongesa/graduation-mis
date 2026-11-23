"""enrol_participant: consent is required and enrolment is all-or-nothing (SPEC.md §6.2)."""

import datetime as dt
import logging

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.models import Role
from apps.participants.models import (
    ConsentMethod,
    ConsentRecord,
    Participant,
    ParticipantIdentity,
    ParticipantStatus,
    Sex,
)
from apps.participants.services import (
    ConsentInput,
    IdentityInput,
    PersonInput,
    enrol_participant,
)
from tests.factories import (
    CohortFactory,
    HouseholdFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db

PERSON = PersonInput(first_name="Halima", last_name="Wanjiru", sex=Sex.FEMALE, year_of_birth=1988)
IDENTITY = IdentityInput(national_id="NID-55501234", phone_number="+254700123456")


@pytest.fixture
def household(programme):
    return HouseholdFactory(programme=programme)


@pytest.fixture
def cohort(household):
    return CohortFactory(programme=household.programme)


@pytest.fixture
def officer(household):
    return ProgrammeMembershipFactory(programme=household.programme, role=Role.ME_OFFICER).user


def consent_by(user, **changes):
    fields = {
        "consent_version": "v1",
        "obtained_at": timezone.now() - dt.timedelta(hours=1),
        "obtained_by": user,
        "method": ConsentMethod.THUMBPRINT,
    }
    return ConsentInput(**{**fields, **changes})


def enrol(household, cohort, consent, identity=IDENTITY, person=PERSON):
    return enrol_participant(
        household=household, cohort=cohort, person=person, identity=identity, consent=consent
    )


def assert_nothing_saved():
    assert not Participant.objects.exists()
    assert not ConsentRecord.objects.exists()
    assert not ParticipantIdentity.objects.exists()


def test_enrolment_creates_participant_consent_and_identity(household, cohort, officer):
    participant = enrol(household, cohort, consent_by(officer))

    participant.refresh_from_db()
    assert participant.status == ParticipantStatus.ENROLLED
    assert participant.code.startswith(f"{household.programme.code_prefix}-")
    assert participant.code.endswith("-000001")
    consent = participant.consent_records.get()
    assert (consent.obtained_by, consent.method) == (officer, ConsentMethod.THUMBPRINT)
    assert participant.identity.national_id == IDENTITY.national_id


def test_identity_is_optional(household, cohort, officer):
    participant = enrol(household, cohort, consent_by(officer), identity=None)

    assert not ParticipantIdentity.objects.filter(participant=participant).exists()


def test_enrolment_without_consent_is_rejected(household, cohort):
    with pytest.raises(ValidationError, match="Consent must be recorded"):
        enrol(household, cohort, consent=None)

    assert_nothing_saved()


def test_consent_obtained_in_the_future_is_rejected(household, cohort, officer):
    future = timezone.now() + dt.timedelta(days=1)

    with pytest.raises(ValidationError) as exc:
        enrol(household, cohort, consent_by(officer, obtained_at=future))

    assert "obtained_at" in exc.value.message_dict
    assert_nothing_saved()


def test_consent_must_be_obtained_by_a_programme_member(household, cohort):
    with pytest.raises(ValidationError) as exc:
        enrol(household, cohort, consent_by(UserFactory()))

    assert "obtained_by" in exc.value.message_dict
    assert_nothing_saved()


def test_member_of_another_programme_cannot_obtain_consent(household, cohort):
    outsider = ProgrammeMembershipFactory().user  # member of a different programme

    with pytest.raises(ValidationError) as exc:
        enrol(household, cohort, consent_by(outsider))

    assert "obtained_by" in exc.value.message_dict


def test_cohort_must_be_in_the_household_programme(household, officer):
    with pytest.raises(ValidationError) as exc:
        enrol(household, CohortFactory(), consent_by(officer))

    assert "cohort" in exc.value.message_dict
    assert_nothing_saved()


def test_year_of_birth_in_the_future_is_rejected(household, cohort, officer):
    person = PersonInput("Halima", "Wanjiru", Sex.FEMALE, timezone.now().year + 1)

    with pytest.raises(ValidationError) as exc:
        enrol(household, cohort, consent_by(officer), person=person)

    assert "year_of_birth" in exc.value.message_dict


def test_invalid_identity_rolls_back_the_whole_enrolment(household, cohort, officer):
    bad_identity = IdentityInput(national_id="NID-1", phone_number="0700 123 456")

    with pytest.raises(ValidationError):
        enrol(household, cohort, consent_by(officer), identity=bad_identity)

    assert_nothing_saved()


def test_invalid_consent_rolls_back_the_whole_enrolment(household, cohort, officer):
    with pytest.raises(ValidationError):
        enrol(household, cohort, consent_by(officer, method="email"))

    assert_nothing_saved()


def test_enrolment_logs_codes_but_no_personal_data(household, cohort, officer, caplog):
    caplog.set_level(logging.DEBUG)

    participant = enrol(household, cohort, consent_by(officer))

    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert participant.code in logged
    for value in (PERSON.first_name, PERSON.last_name, IDENTITY.national_id, IDENTITY.phone_number):
        assert value not in logged
