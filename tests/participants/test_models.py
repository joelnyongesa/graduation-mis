"""Participants models: database constraints and clean() rules (SPEC.md §6.2, §11.1)."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.participants.models import ExitReason, ParticipantIdentity, ParticipantStatus
from tests.factories import (
    AdminAreaFactory,
    CohortFactory,
    ConsentRecordFactory,
    HouseholdFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeFactory,
)

pytestmark = pytest.mark.django_db


def rejected_by_database(factory, **fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        factory(**fields)


# --- Cohort


def test_cohort_must_end_after_it_starts():
    rejected_by_database(
        CohortFactory, start_date=dt.date(2026, 1, 1), end_date=dt.date(2026, 1, 1)
    )


def test_cohort_names_are_unique_within_a_programme():
    cohort = CohortFactory(name="2026 intake")
    rejected_by_database(CohortFactory, programme=cohort.programme, name="2026 intake")


# --- Household


def test_factory_household_is_valid(programme):
    HouseholdFactory(programme=programme).full_clean()


def test_household_code_must_be_unique():
    HouseholdFactory(code="KEN-2026-000001")
    rejected_by_database(HouseholdFactory, code="KEN-2026-000001")


def test_household_size_must_be_at_least_one():
    rejected_by_database(HouseholdFactory, size=0)


def test_household_score_cannot_be_negative():
    rejected_by_database(HouseholdFactory, eligibility_score=-1)


def test_household_area_must_be_at_the_lowest_level(programme):
    household = HouseholdFactory.build(
        programme=programme, area=AdminAreaFactory(programme=programme)
    )

    with pytest.raises(ValidationError) as exc:
        household.full_clean()

    assert "area" in exc.value.message_dict


def test_household_area_must_be_in_the_same_programme(programme):
    household = HouseholdFactory.build(
        programme=programme, area=AdminAreaFactory.lowest_level_in(ProgrammeFactory())
    )

    with pytest.raises(ValidationError) as exc:
        household.full_clean()

    assert "area" in exc.value.message_dict


def test_household_answers_must_match_the_programme_questions(programme):
    household = HouseholdFactory.build(
        programme=programme, eligibility_answers={"x": True}, eligibility_score=0
    )

    with pytest.raises(ValidationError) as exc:
        household.full_clean()

    assert "eligibility_answers" in exc.value.message_dict


# --- Participant


def test_participant_code_must_be_unique():
    ParticipantFactory(code="KEN-2026-000009")
    rejected_by_database(ParticipantFactory, code="KEN-2026-000009")


def test_participant_sex_must_be_a_known_choice():
    rejected_by_database(ParticipantFactory, sex="unknown")


def test_participant_status_must_be_a_known_choice():
    rejected_by_database(ParticipantFactory, status="paused")


def test_participant_exit_reason_must_be_a_known_choice():
    rejected_by_database(ParticipantFactory, status=ParticipantStatus.EXITED, exit_reason="bored")


@pytest.mark.parametrize("year", [1899, 2101])
def test_participant_year_of_birth_must_be_plausible(year):
    rejected_by_database(ParticipantFactory, year_of_birth=year)


def test_exited_participant_needs_an_exit_reason():
    rejected_by_database(ParticipantFactory, status=ParticipantStatus.EXITED)


def test_participant_still_in_programme_cannot_have_an_exit_reason():
    rejected_by_database(ParticipantFactory, exit_reason=ExitReason.MOVED_AWAY)


def test_exited_participant_with_reason_is_accepted():
    ParticipantFactory(status=ParticipantStatus.EXITED, exit_reason=ExitReason.MOVED_AWAY)


def test_only_exited_participants_can_be_anonymised():
    rejected_by_database(ParticipantFactory, anonymised_at=timezone.now())


def test_participant_str_is_the_code_not_the_name():
    participant = ParticipantFactory(code="KEN-2026-000010", first_name="Amina")

    assert str(participant) == "KEN-2026-000010"


# --- ParticipantIdentity


def test_participant_has_at_most_one_identity():
    identity = ParticipantIdentityFactory()
    rejected_by_database(ParticipantIdentityFactory, participant=identity.participant)


@pytest.mark.parametrize("phone", ["0700000000", "+0700000000", "+2547", "+2547000000000a"])
def test_phone_number_must_be_international_format(phone):
    rejected_by_database(ParticipantIdentityFactory, phone_number=phone)


def test_phone_number_may_be_blank():
    ParticipantIdentityFactory(phone_number="")


def test_deleting_identity_keeps_the_participant():
    identity = ParticipantIdentityFactory()
    participant = identity.participant

    identity.delete()

    participant.refresh_from_db()
    assert not ParticipantIdentity.objects.filter(participant=participant).exists()


# --- ConsentRecord


def test_consent_method_must_be_a_known_choice():
    rejected_by_database(ConsentRecordFactory, method="email")


def test_consent_version_cannot_be_blank():
    rejected_by_database(ConsentRecordFactory, consent_version="")


def test_consent_cannot_be_withdrawn_before_it_was_obtained():
    obtained = dt.datetime(2026, 1, 15, tzinfo=dt.UTC)
    rejected_by_database(
        ConsentRecordFactory, obtained_at=obtained, withdrawn_at=obtained - dt.timedelta(days=1)
    )


def test_participant_has_at_most_one_active_consent():
    consent = ConsentRecordFactory()
    rejected_by_database(ConsentRecordFactory, participant=consent.participant)


def test_new_consent_is_allowed_after_withdrawal():
    consent = ConsentRecordFactory(withdrawn_at=dt.datetime(2026, 2, 1, tzinfo=dt.UTC))

    ConsentRecordFactory(participant=consent.participant)
