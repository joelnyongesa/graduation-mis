"""AdminArea: database constraints and tree rules (SPEC.md §6.1, ADR 0008)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from tests.factories import AdminAreaFactory, ProgrammeFactory

pytestmark = pytest.mark.django_db


def assert_rejected_by_database(**fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        AdminAreaFactory(**fields)


def test_area_code_must_be_unique_within_a_programme():
    top = AdminAreaFactory(code="KE-01")
    assert_rejected_by_database(programme=top.programme, code="KE-01")


def test_same_area_code_is_allowed_in_another_programme():
    AdminAreaFactory(code="KE-01")
    AdminAreaFactory(code="KE-01")  # different programme from the SubFactory


def test_sibling_areas_cannot_share_a_name():
    top = AdminAreaFactory()
    AdminAreaFactory.child_of(top, name="Kiwanja")
    with pytest.raises(IntegrityError), transaction.atomic():
        AdminAreaFactory.child_of(top, name="Kiwanja")


def test_top_level_areas_cannot_share_a_name_in_one_programme():
    top = AdminAreaFactory(name="Marsabit")
    assert_rejected_by_database(programme=top.programme, name="Marsabit")


def test_area_without_parent_must_be_level_zero():
    assert_rejected_by_database(level=1)


def test_area_with_parent_cannot_be_level_zero():
    top = AdminAreaFactory()
    assert_rejected_by_database(programme=top.programme, parent=top, level=0)


def test_level_names_come_from_the_programme(programme):
    area = AdminAreaFactory.lowest_level_in(programme)

    assert area.level_name == programme.admin_level_names[-1]
    assert area.is_lowest_level
    assert area.parent.level_name == programme.admin_level_names[-2]
    assert not area.parent.is_lowest_level
    area.full_clean()


def test_kenya_and_kaduna_name_their_levels_differently():
    kenya = AdminAreaFactory(programme=ProgrammeFactory(admin_level_names=["County", "Ward"]))
    kaduna = AdminAreaFactory(programme=ProgrammeFactory(admin_level_names=["State", "LGA"]))

    assert (kenya.level_name, kaduna.level_name) == ("County", "State")


def test_clean_rejects_level_deeper_than_the_programme_has(programme):
    area = AdminAreaFactory.lowest_level_in(programme)
    too_deep = AdminAreaFactory.build(
        programme=programme, parent=area, level=area.level + 1, code="X-1"
    )

    with pytest.raises(ValidationError) as exc:
        too_deep.full_clean()

    assert "level" in exc.value.message_dict


def test_clean_rejects_level_that_skips_a_step():
    top = AdminAreaFactory()
    skipping = AdminAreaFactory.build(programme=top.programme, parent=top, level=2, code="X-2")

    with pytest.raises(ValidationError) as exc:
        skipping.full_clean()

    assert "level" in exc.value.message_dict


def test_clean_rejects_parent_from_another_programme():
    other_top = AdminAreaFactory()
    area = AdminAreaFactory.build(
        programme=ProgrammeFactory(), parent=other_top, level=1, code="X-3"
    )

    with pytest.raises(ValidationError) as exc:
        area.full_clean()

    assert "parent" in exc.value.message_dict


def test_clean_rejects_non_top_level_without_parent():
    area = AdminAreaFactory.build(programme=ProgrammeFactory(), level=1, code="X-4")

    with pytest.raises(ValidationError) as exc:
        area.full_clean()

    assert "parent" in exc.value.message_dict


def test_programme_cannot_drop_levels_that_have_areas(programme):
    AdminAreaFactory.lowest_level_in(programme)
    programme.admin_level_names = programme.admin_level_names[:-1]

    with pytest.raises(ValidationError) as exc:
        programme.full_clean()

    assert "admin_level_names" in exc.value.message_dict


def test_programme_can_add_a_level_below_existing_areas(programme):
    AdminAreaFactory.lowest_level_in(programme)
    programme.admin_level_names = [*programme.admin_level_names, "Household cluster"]

    programme.full_clean()
