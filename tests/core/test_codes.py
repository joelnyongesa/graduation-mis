"""Human-readable codes <PREFIX>-<YEAR>-<6 digits> (SPEC.md §6, ADR 0009)."""

import datetime as dt

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.models import CodeEntity, CodeSequence
from apps.core.services import next_code
from tests.factories import ProgrammeFactory

pytestmark = pytest.mark.django_db

DAY = dt.date(2026, 3, 1)


def test_codes_start_at_one_and_increase(programme):
    first = next_code(programme=programme, entity=CodeEntity.HOUSEHOLD, on=DAY)
    second = next_code(programme=programme, entity=CodeEntity.HOUSEHOLD, on=DAY)

    prefix = programme.code_prefix
    assert (first, second) == (f"{prefix}-2026-000001", f"{prefix}-2026-000002")


def test_each_programme_and_record_type_has_its_own_numbers():
    kenya = ProgrammeFactory(code_prefix="KEN")
    kaduna = ProgrammeFactory(code_prefix="NGA")
    next_code(programme=kenya, entity=CodeEntity.HOUSEHOLD, on=DAY)

    assert next_code(programme=kaduna, entity=CodeEntity.HOUSEHOLD, on=DAY) == "NGA-2026-000001"
    assert next_code(programme=kenya, entity=CodeEntity.PARTICIPANT, on=DAY) == "KEN-2026-000001"


def test_numbering_restarts_each_year():
    programme = ProgrammeFactory(code_prefix="KEN")
    next_code(programme=programme, entity=CodeEntity.HOUSEHOLD, on=DAY)

    code = next_code(programme=programme, entity=CodeEntity.HOUSEHOLD, on=dt.date(2027, 1, 1))

    assert code == "KEN-2027-000001"


def test_default_year_is_today_in_the_programme_time_zone(monkeypatch):
    # 22:00 UTC on 31 December is already 1 January in Nairobi (UTC+3).
    monkeypatch.setattr(timezone, "now", lambda: dt.datetime(2026, 12, 31, 22, tzinfo=dt.UTC))
    programme = ProgrammeFactory(code_prefix="KEN", timezone="Africa/Nairobi")

    assert next_code(programme=programme, entity=CodeEntity.HOUSEHOLD) == "KEN-2027-000001"


def test_running_out_of_numbers_is_an_error_not_a_seven_digit_code():
    programme = ProgrammeFactory()
    CodeSequence.objects.create(
        programme=programme, entity=CodeEntity.HOUSEHOLD, year=2026, last_value=999_999
    )

    with pytest.raises(ValidationError, match="No codes left"):
        next_code(programme=programme, entity=CodeEntity.HOUSEHOLD, on=DAY)


def test_sequence_is_unique_per_programme_entity_and_year():
    programme = ProgrammeFactory()
    CodeSequence.objects.create(programme=programme, entity=CodeEntity.HOUSEHOLD, year=2026)

    with pytest.raises(IntegrityError), transaction.atomic():
        CodeSequence.objects.create(programme=programme, entity=CodeEntity.HOUSEHOLD, year=2026)


def test_sequence_entity_must_be_known():
    with pytest.raises(IntegrityError), transaction.atomic():
        CodeSequence.objects.create(programme=ProgrammeFactory(), entity="spaceship", year=2026)


def test_sequence_cannot_exceed_six_digits():
    with pytest.raises(IntegrityError), transaction.atomic():
        CodeSequence.objects.create(
            programme=ProgrammeFactory(),
            entity=CodeEntity.HOUSEHOLD,
            year=2026,
            last_value=1_000_000,
        )


@pytest.mark.parametrize("entity", list(CodeEntity))
def test_every_record_type_gets_codes(programme, entity):
    expected = f"{programme.code_prefix}-2026-000001"
    assert next_code(programme=programme, entity=entity, on=DAY) == expected
