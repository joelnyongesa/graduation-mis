"""Validation of the programme's eligibility-questions JSON and of household answers to it.

Hand-written instead of using a JSON Schema library: the shape is small and fixed, and plain
Python gives clear error messages that name the exact place of the problem.

Shape of `Programme.eligibility_questions`::

    {"questions": [
        {"key": "no_livestock", "label": "Household owns no livestock",
         "type": "boolean", "points": 3},
        {"key": "meals_per_day", "label": "Meals eaten yesterday", "type": "choice",
         "options": [{"value": "one", "label": "One", "points": 3},
                     {"value": "three_plus", "label": "Three or more", "points": 0}]}
    ]}

A "boolean" question scores its points when the answer is true. A "choice" question scores the
points of the chosen option. Households answer with ``{"<key>": <bool or option value>, ...}``.
"""

from __future__ import annotations

import re
from typing import Any, NoReturn

from django.core.exceptions import ValidationError

KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
MAX_QUESTIONS = 30
MIN_OPTIONS = 2
MAX_OPTIONS = 20
MAX_POINTS = 100
MAX_LABEL_LENGTH = 200

QUESTION_TYPES = ("boolean", "choice")
_BOOLEAN_KEYS = {"key", "label", "type", "points"}
_CHOICE_KEYS = {"key", "label", "type", "options"}
_OPTION_KEYS = {"value", "label", "points"}


def _fail(path: str, problem: str) -> NoReturn:
    raise ValidationError(f"{path}: {problem}", code="invalid_eligibility")


def _check_exact_keys(obj: Any, allowed: set[str], path: str) -> None:
    if not isinstance(obj, dict):
        _fail(path, "must be an object")
    missing = allowed - obj.keys()
    unknown = obj.keys() - allowed
    if missing:
        _fail(path, f"missing {', '.join(sorted(missing))}")
    if unknown:
        _fail(path, f"unknown {', '.join(sorted(unknown))}")


def _check_points(value: Any, path: str) -> None:
    # bool is a subclass of int in Python, so True would otherwise pass as 1.
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(path, "must be a whole number")
    if not 0 <= value <= MAX_POINTS:
        _fail(path, f"must be between 0 and {MAX_POINTS}")


def _check_label(value: Any, path: str) -> None:
    if not isinstance(value, str) or not value.strip():
        _fail(path, "must be non-empty text")
    if len(value) > MAX_LABEL_LENGTH:
        _fail(path, f"must be at most {MAX_LABEL_LENGTH} characters")


def _check_slug(value: Any, path: str) -> None:
    if not isinstance(value, str) or not KEY_PATTERN.match(value):
        _fail(path, "must be lowercase letters, digits or _, starting with a letter (max 50)")


def _check_options(options: Any, path: str) -> None:
    if not isinstance(options, list) or not MIN_OPTIONS <= len(options) <= MAX_OPTIONS:
        _fail(path, f"must be a list of {MIN_OPTIONS} to {MAX_OPTIONS} options")
    seen: set[str] = set()
    for i, option in enumerate(options):
        opath = f"{path}[{i}]"
        _check_exact_keys(option, _OPTION_KEYS, opath)
        _check_slug(option["value"], f"{opath}.value")
        if option["value"] in seen:
            _fail(f"{opath}.value", f"duplicate value {option['value']!r}")
        seen.add(option["value"])
        _check_label(option["label"], f"{opath}.label")
        _check_points(option["points"], f"{opath}.points")


def _check_question(question: Any, path: str) -> None:
    if not isinstance(question, dict):
        _fail(path, "must be an object")
    qtype = question.get("type")
    if qtype not in QUESTION_TYPES:
        _fail(f"{path}.type", f"must be one of {', '.join(QUESTION_TYPES)}")
    _check_exact_keys(question, _BOOLEAN_KEYS if qtype == "boolean" else _CHOICE_KEYS, path)
    _check_slug(question["key"], f"{path}.key")
    _check_label(question["label"], f"{path}.label")
    if qtype == "boolean":
        _check_points(question["points"], f"{path}.points")
    else:
        _check_options(question["options"], f"{path}.options")


def validate_eligibility_questions(data: Any) -> None:
    """Raise ValidationError unless `data` is a valid eligibility-questions document."""
    _check_exact_keys(data, {"questions"}, "eligibility_questions")
    questions = data["questions"]
    if not isinstance(questions, list) or not 1 <= len(questions) <= MAX_QUESTIONS:
        _fail("questions", f"must be a list of 1 to {MAX_QUESTIONS} questions")
    seen: set[str] = set()
    for i, question in enumerate(questions):
        _check_question(question, f"questions[{i}]")
        if question["key"] in seen:
            _fail(f"questions[{i}].key", f"duplicate key {question['key']!r}")
        seen.add(question["key"])


def validate_eligibility_answers(questions: dict[str, Any], answers: Any) -> None:
    """Raise ValidationError unless `answers` answers every question in `questions`, and only those.

    `questions` must already be valid (see validate_eligibility_questions).
    """
    if not isinstance(answers, dict):
        _fail("eligibility_answers", "must be an object")
    expected = {q["key"] for q in questions["questions"]}
    missing = expected - answers.keys()
    unknown = answers.keys() - expected
    if missing:
        _fail("eligibility_answers", f"missing {', '.join(sorted(missing))}")
    if unknown:
        _fail("eligibility_answers", f"unknown {', '.join(sorted(unknown))}")
    for question in questions["questions"]:
        key = question["key"]
        answer = answers[key]
        if question["type"] == "boolean":
            if not isinstance(answer, bool):
                _fail(f"eligibility_answers.{key}", "must be true or false")
        elif answer not in {o["value"] for o in question["options"]}:
            _fail(f"eligibility_answers.{key}", "is not one of the options")
