"""Participants services: eligibility scoring and household registration."""

import pytest
from django.core.exceptions import ValidationError

from apps.core.models import CodeEntity, CodeSequence
from apps.participants.models import Household
from apps.participants.services import compute_eligibility_score, register_household
from tests.factories import AdminAreaFactory, ProgrammeFactory, default_answers

pytestmark = pytest.mark.django_db

QUESTIONS = {
    "questions": [
        {"key": "no_land", "label": "No land", "type": "boolean", "points": 3},
        {
            "key": "meals",
            "label": "Meals",
            "type": "choice",
            "options": [
                {"value": "one", "label": "One", "points": 4},
                {"value": "three", "label": "Three", "points": 0},
            ],
        },
    ]
}


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({"no_land": True, "meals": "one"}, 7),
        ({"no_land": True, "meals": "three"}, 3),
        ({"no_land": False, "meals": "one"}, 4),
        ({"no_land": False, "meals": "three"}, 0),
    ],
)
def test_score_sums_points_for_true_booleans_and_chosen_options(answers, expected):
    assert compute_eligibility_score(QUESTIONS, answers) == expected


def test_demo_programmes_score_their_own_questions(programme):
    # Every boolean true and the first (highest) option of each choice: the maximum score.
    expected = sum(
        q["points"] if q["type"] == "boolean" else q["options"][0]["points"]
        for q in programme.eligibility_questions["questions"]
    )
    questions = programme.eligibility_questions

    assert compute_eligibility_score(questions, default_answers(programme)) == expected


def test_register_household_assigns_code_and_score(programme):
    area = AdminAreaFactory.lowest_level_in(programme)

    household = register_household(
        programme=programme, area=area, size=5, eligibility_answers=default_answers(programme)
    )

    household.refresh_from_db()
    assert household.code.startswith(f"{programme.code_prefix}-")
    assert household.code.endswith("-000001")
    assert household.eligibility_score == compute_eligibility_score(
        programme.eligibility_questions, household.eligibility_answers
    )


def test_register_household_rejects_area_above_lowest_level(programme):
    with pytest.raises(ValidationError):
        register_household(
            programme=programme,
            area=AdminAreaFactory(programme=programme),
            size=3,
            eligibility_answers=default_answers(programme),
        )
    assert not Household.objects.exists()


def test_register_household_rejects_area_in_another_programme(programme):
    with pytest.raises(ValidationError):
        register_household(
            programme=programme,
            area=AdminAreaFactory.lowest_level_in(ProgrammeFactory()),
            size=3,
            eligibility_answers=default_answers(programme),
        )
    assert not Household.objects.exists()


def test_register_household_rejects_invalid_answers(programme):
    with pytest.raises(ValidationError):
        register_household(
            programme=programme,
            area=AdminAreaFactory.lowest_level_in(programme),
            size=3,
            eligibility_answers={},
        )
    assert not Household.objects.exists()


def test_failed_registration_does_not_use_up_a_code(programme):
    area = AdminAreaFactory.lowest_level_in(programme)
    with pytest.raises(ValidationError):
        register_household(
            programme=programme, area=area, size=0, eligibility_answers=default_answers(programme)
        )

    household = register_household(
        programme=programme, area=area, size=2, eligibility_answers=default_answers(programme)
    )

    assert household.code.endswith("-000001")


def test_failed_household_save_does_not_use_up_a_code(programme, monkeypatch):
    area = AdminAreaFactory.lowest_level_in(programme)
    answers = default_answers(programme)

    def broken_save(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(Household, "save", broken_save)
    with pytest.raises(RuntimeError):
        register_household(programme=programme, area=area, size=4, eligibility_answers=answers)

    assert not CodeSequence.objects.filter(
        programme=programme, entity=CodeEntity.HOUSEHOLD, last_value__gt=0
    ).exists()
