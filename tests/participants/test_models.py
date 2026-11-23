"""Participants models: database constraints and clean() rules (SPEC.md §6.2, §11.1)."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from tests.factories import AdminAreaFactory, CohortFactory, HouseholdFactory, ProgrammeFactory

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
