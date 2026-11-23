"""Programme: database constraints and configuration validation (SPEC.md §6.1, §11.1)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from tests.factories import HouseholdFactory, ProgrammeFactory

pytestmark = pytest.mark.django_db


def assert_rejected_by_database(**fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        ProgrammeFactory(**fields)


def test_demo_programmes_are_valid(programme):
    programme.full_clean()


def test_programme_code_must_be_unique():
    ProgrammeFactory(code="KEN-GRAD")
    assert_rejected_by_database(code="KEN-GRAD")


def test_programme_code_prefix_must_be_unique():
    ProgrammeFactory(code_prefix="KEN")
    assert_rejected_by_database(code_prefix="KEN")


@pytest.mark.parametrize("prefix", ["KE", "ken", "K3N"])
def test_code_prefix_must_be_three_capital_letters(prefix):
    assert_rejected_by_database(code_prefix=prefix)


@pytest.mark.parametrize("country", ["K", "ke", "K1"])
def test_country_code_must_be_two_capital_letters(country):
    assert_rejected_by_database(country_code=country)


@pytest.mark.parametrize("currency", ["KE", "kes", "K3S"])
def test_currency_must_be_three_capital_letters(currency):
    assert_rejected_by_database(currency=currency)


@pytest.mark.parametrize("levels", [[], ["L1", "L2", "L3", "L4", "L5", "L6", "L7"]])
def test_admin_levels_must_number_between_one_and_six(levels):
    assert_rejected_by_database(admin_level_names=levels)


def test_clean_rejects_unknown_timezone():
    programme = ProgrammeFactory.build(timezone="Africa/Atlantis")

    with pytest.raises(ValidationError) as exc:
        programme.full_clean()

    assert "timezone" in exc.value.message_dict


@pytest.mark.parametrize(
    "levels",
    [[], ["County", " "], ["Ward", "ward"], ["L1", "L2", "L3", "L4", "L5", "L6", "L7"]],
    ids=["none", "blank", "duplicate-ignoring-case", "too-many"],
)
def test_clean_rejects_bad_admin_level_names(levels):
    programme = ProgrammeFactory.build(admin_level_names=levels)

    with pytest.raises(ValidationError) as exc:
        programme.full_clean()

    assert "admin_level_names" in exc.value.message_dict


def test_clean_rejects_invalid_eligibility_questions():
    programme = ProgrammeFactory.build(eligibility_questions={"questions": []})

    with pytest.raises(ValidationError) as exc:
        programme.full_clean()

    assert "eligibility_questions" in exc.value.message_dict


def test_eligibility_questions_are_frozen_once_households_exist(programme):
    HouseholdFactory(programme=programme)
    programme.eligibility_questions["questions"][0]["points"] += 1

    with pytest.raises(ValidationError) as exc:
        programme.full_clean()

    assert "eligibility_questions" in exc.value.message_dict


def test_eligibility_questions_can_change_before_any_household(programme):
    programme.eligibility_questions["questions"][0]["points"] += 1

    programme.full_clean()


def test_other_fields_can_change_once_households_exist(programme):
    HouseholdFactory(programme=programme)
    programme.name = "Renamed"

    programme.full_clean()
