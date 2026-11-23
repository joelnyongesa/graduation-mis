"""Which of our fields each form type fills, and how a form mapping is checked (ADR 0014).

A `FormMapping.field_map` maps *our field* → *payload key*. Our fields are fixed here per target,
except the enrolment's eligibility answers, which follow the programme's own questions
(`eligibility.<question key>`). That is the only place the two demo programmes differ.
"""

from __future__ import annotations

from typing import Any

from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import FieldErrors, Programme
from apps.monitoring.models import CHECKLIST_ITEMS

ELIGIBILITY_PREFIX = "eligibility."
CHECKLIST_PREFIX = "checklist."


class Target(models.TextChoices):
    """What a form creates."""

    HOUSEHOLD_ENROLMENT = "household_enrolment", _("Household enrolment")
    MENTOR_VISIT = "mentor_visit", _("Mentor visit")
    OUTCOME_SURVEY = "outcome_survey", _("Outcome survey")


_REQUIRED: dict[Target, frozenset[str]] = {
    Target.HOUSEHOLD_ENROLMENT: frozenset(
        {
            "actor_email",
            "area_code",
            "household_size",
            "cohort_name",
            "first_name",
            "last_name",
            "sex",
            "year_of_birth",
            "consent_version",
            "consent_method",
            "consent_obtained_at",
        }
    ),
    Target.MENTOR_VISIT: frozenset(
        {"actor_email", "business_code", "visited_on"}
        | {CHECKLIST_PREFIX + item for item in CHECKLIST_ITEMS}
    ),
    Target.OUTCOME_SURVEY: frozenset(
        {
            "household_code",
            "round",
            "conducted_on",
            "monthly_income",
            "monthly_savings",
            "asset_value",
            "food_secure",
        }
    ),
}

_OPTIONAL: dict[Target, frozenset[str]] = {
    Target.HOUSEHOLD_ENROLMENT: frozenset({"national_id", "phone_number"}),
    Target.MENTOR_VISIT: frozenset({"notes"}),
    Target.OUTCOME_SURVEY: frozenset({"children_in_school"}),
}

# Values of these fields are replaced with REDACTED in a payload once it has been processed.
PERSONAL_FIELDS = frozenset({"first_name", "last_name", "national_id", "phone_number"})
REDACTED = "[redacted]"


def required_fields(target: Target, programme: Programme) -> frozenset[str]:
    """Fields a mapping for `target` must map. Enrolment adds one per eligibility question."""
    fields = set(_REQUIRED[target])
    if target == Target.HOUSEHOLD_ENROLMENT:
        questions = programme.eligibility_questions["questions"]
        fields |= {ELIGIBILITY_PREFIX + q["key"] for q in questions}
    return frozenset(fields)


def allowed_fields(target: Target, programme: Programme) -> frozenset[str]:
    """Every field a mapping for `target` may map."""
    return required_fields(target, programme) | _OPTIONAL[target]


def field_map_errors(field_map: Any, target: Target, programme: Programme) -> list[str]:
    """Problems with a field map, as messages; empty when it is valid."""
    if not isinstance(field_map, dict):
        return [str(_("Must be an object of our field → payload key."))]
    errors: list[str] = []
    unknown = set(field_map) - allowed_fields(target, programme)
    missing = required_fields(target, programme) - set(field_map)
    if unknown:
        errors.append(str(_("Unknown fields: %s.")) % ", ".join(sorted(unknown)))
    if missing:
        errors.append(str(_("Missing required fields: %s.")) % ", ".join(sorted(missing)))
    blank = sorted(k for k, v in field_map.items() if not isinstance(v, str) or not v.strip())
    if blank:
        errors.append(str(_("Payload keys must be non-empty text: %s.")) % ", ".join(blank))
    return errors


def field_map_error_dict(field_map: Any, target: Target, programme: Programme) -> FieldErrors:
    """`field_map_errors` shaped for ValidationError."""
    errors = field_map_errors(field_map, target, programme)
    return {"field_map": list(errors)} if errors else {}
