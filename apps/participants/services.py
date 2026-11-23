"""Write operations for households and participants.

Log only codes and UUIDs, never names, national IDs or phone numbers (SPEC.md §8.3).
"""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction

from apps.core.models import AdminArea, CodeEntity, Programme
from apps.core.schemas import validate_eligibility_answers
from apps.core.services import next_code

from .models import Household

logger = logging.getLogger(__name__)


def compute_eligibility_score(questions: dict[str, Any], answers: dict[str, Any]) -> int:
    """Sum the points earned by `answers`. Pure; both arguments must already be valid.

    A boolean question scores its points when the answer is true; a choice question scores the
    points of the chosen option.
    """
    score = 0
    for question in questions["questions"]:
        answer = answers[question["key"]]
        if question["type"] == "boolean":
            score += question["points"] if answer else 0
        else:
            score += next(o["points"] for o in question["options"] if o["value"] == answer)
    return score


@transaction.atomic
def register_household(
    *,
    programme: Programme,
    area: AdminArea,
    size: int,
    eligibility_answers: dict[str, Any],
) -> Household:
    """Create a household with a new code and its eligibility score.

    Rules: the area is in the programme at its lowest level; the answers answer exactly the
    programme's eligibility questions (ADR 0008).
    """
    household = Household(
        programme=programme, area=area, size=size, eligibility_answers=eligibility_answers
    )
    # Validate the answers before scoring, so scoring never sees malformed input.
    validate_eligibility_answers(programme.eligibility_questions, eligibility_answers)
    household.eligibility_score = compute_eligibility_score(
        programme.eligibility_questions, eligibility_answers
    )
    household.full_clean(exclude=["code"])  # the code is assigned only once data is valid
    household.code = next_code(programme=programme, entity=CodeEntity.HOUSEHOLD)
    household.save()
    logger.info("Registered household %s (%s)", household.code, household.pk)
    return household
