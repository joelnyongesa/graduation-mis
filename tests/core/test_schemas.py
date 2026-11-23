"""Eligibility-questions JSON and household answers (apps/core/schemas.py)."""

import copy

import pytest
from django.core.exceptions import ValidationError

from apps.core.demo_data import DEMO_PROGRAMMES, KENYA
from apps.core.schemas import validate_eligibility_answers, validate_eligibility_questions


def questions():
    return copy.deepcopy(KENYA["eligibility_questions"])


def valid_answers():
    return {
        "no_livestock": True,
        "meals_per_day": "two",
        "roof_material": "grass",
        "female_headed": False,
    }


@pytest.mark.parametrize("name", sorted(DEMO_PROGRAMMES))
def test_demo_programme_questions_are_valid(name):
    validate_eligibility_questions(DEMO_PROGRAMMES[name]["eligibility_questions"])


def break_document(change):
    data = questions()
    change(data)
    return data


INVALID_DOCUMENTS = {
    "unknown-top-level-key": lambda d: d.update(extra=1),
    "no-questions": lambda d: d.update(questions=[]),
    "questions-not-a-list": lambda d: d.update(questions={}),
    "too-many-questions": lambda d: d.update(questions=d["questions"] * 8),
    "question-not-an-object": lambda d: d["questions"].append("q"),
    "unknown-type": lambda d: d["questions"][0].update(type="number"),
    "missing-label": lambda d: d["questions"][0].pop("label"),
    "unknown-question-key": lambda d: d["questions"][0].update(hint="x"),
    "boolean-with-options": lambda d: d["questions"][0].update(options=[]),
    "bad-key-format": lambda d: d["questions"][0].update(key="No Livestock"),
    "duplicate-key": lambda d: d["questions"][1].update(key="no_livestock"),
    "blank-label": lambda d: d["questions"][0].update(label="  "),
    "label-too-long": lambda d: d["questions"][0].update(label="x" * 201),
    "points-negative": lambda d: d["questions"][0].update(points=-1),
    "points-too-high": lambda d: d["questions"][0].update(points=101),
    "points-not-integer": lambda d: d["questions"][0].update(points=1.5),
    "points-boolean": lambda d: d["questions"][0].update(points=True),
    "one-option": lambda d: d["questions"][1].update(options=d["questions"][1]["options"][:1]),
    "options-not-a-list": lambda d: d["questions"][1].update(options="one,two"),
    "duplicate-option-value": lambda d: d["questions"][1]["options"][1].update(value="one"),
    "option-unknown-key": lambda d: d["questions"][1]["options"][0].update(score=1),
    "option-bad-value": lambda d: d["questions"][1]["options"][0].update(value="One!"),
    "option-blank-label": lambda d: d["questions"][1]["options"][0].update(label=""),
    "option-points-boolean": lambda d: d["questions"][1]["options"][0].update(points=False),
}


@pytest.mark.parametrize("change", INVALID_DOCUMENTS.values(), ids=INVALID_DOCUMENTS.keys())
def test_invalid_question_documents_are_rejected(change):
    with pytest.raises(ValidationError):
        validate_eligibility_questions(break_document(change))


def test_question_document_must_be_an_object():
    with pytest.raises(ValidationError):
        validate_eligibility_questions(["not", "an", "object"])


def test_error_message_names_the_exact_location():
    data = break_document(lambda d: d["questions"][1]["options"][0].update(points=True))

    with pytest.raises(ValidationError, match=r"questions\[1\]\.options\[0\]\.points"):
        validate_eligibility_questions(data)


def test_valid_answers_pass():
    validate_eligibility_answers(questions(), valid_answers())


INVALID_ANSWERS = {
    "not-an-object": lambda a: ["yes"],
    "missing-answer": lambda a: {k: v for k, v in a.items() if k != "female_headed"},
    "unknown-answer": lambda a: {**a, "extra": True},
    "boolean-as-string": lambda a: {**a, "no_livestock": "yes"},
    "boolean-as-integer": lambda a: {**a, "no_livestock": 1},
    "unknown-option": lambda a: {**a, "meals_per_day": "four"},
}


@pytest.mark.parametrize("change", INVALID_ANSWERS.values(), ids=INVALID_ANSWERS.keys())
def test_invalid_answers_are_rejected(change):
    with pytest.raises(ValidationError):
        validate_eligibility_answers(questions(), change(valid_answers()))
