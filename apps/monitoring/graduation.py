"""The graduation engine: does a household meet its programme's graduation criteria? (ADR 0012)

`evaluate_household` only reads and explains its answer criterion by criterion.
`graduate_household` applies a positive answer and records who triggered it.

Each metric and each operator is a plain function in a dictionary. Configuration chooses among
them; it can never name an attribute or run code (SPEC.md §6.4, §20).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any

from auditlog.context import set_actor
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import User
from apps.core.permissions import Capability, require
from apps.livelihoods.models import BusinessOwner, BusinessStatus, SavingsGroupMembership
from apps.participants.models import Household, Participant, ParticipantStatus

from .models import (
    GraduationCriterion,
    GraduationRecord,
    Metric,
    Operator,
    OutcomeSurvey,
    SurveyRound,
)

logger = logging.getLogger(__name__)

Observed = Decimal | bool | None

# Higher is later. The latest survey is the one with the highest round, whatever its date.
ROUND_ORDER: dict[SurveyRound, int] = {
    SurveyRound.BASELINE: 0,
    SurveyRound.MIDLINE: 1,
    SurveyRound.ENDLINE: 2,
}


class CriterionStatus(StrEnum):
    PASS = "pass"  # noqa: S105 (a criterion status, not a password)
    FAIL = "fail"
    MISSING = "missing"  # no data to judge: fails
    NOT_APPLICABLE = "not_applicable"  # children_in_school empty: passes


PASSING = frozenset({CriterionStatus.PASS, CriterionStatus.NOT_APPLICABLE})


@dataclass(frozen=True)
class HouseholdFacts:
    """Everything the metrics read, gathered once."""

    survey: OutcomeSurvey | None
    has_active_business: bool
    is_savings_group_member: bool


def _from_survey(read: Callable[[OutcomeSurvey], Observed]) -> Callable[[HouseholdFacts], Observed]:
    return lambda facts: None if facts.survey is None else read(facts.survey)


METRICS: dict[Metric, Callable[[HouseholdFacts], Observed]] = {
    Metric.MONTHLY_INCOME: _from_survey(lambda s: s.monthly_income),
    Metric.MONTHLY_SAVINGS: _from_survey(lambda s: s.monthly_savings),
    Metric.ASSET_VALUE: _from_survey(lambda s: s.asset_value),
    Metric.FOOD_SECURE: _from_survey(lambda s: s.food_secure),
    Metric.CHILDREN_IN_SCHOOL: _from_survey(lambda s: s.children_in_school),
    Metric.HAS_ACTIVE_BUSINESS: lambda facts: facts.has_active_business,
    Metric.IS_SAVINGS_GROUP_MEMBER: lambda facts: facts.is_savings_group_member,
}


def _compare(
    test: Callable[[Decimal, Decimal], bool],
) -> Callable[[Observed, Decimal | None], bool]:
    def operator(observed: Observed, threshold: Decimal | None) -> bool:
        # bool is not a Decimal, so a yes/no value never passes a numeric comparison.
        return isinstance(observed, Decimal) and threshold is not None and test(observed, threshold)

    return operator


OPERATORS: dict[Operator, Callable[[Observed, Decimal | None], bool]] = {
    Operator.GTE: _compare(lambda observed, threshold: observed >= threshold),
    Operator.LTE: _compare(lambda observed, threshold: observed <= threshold),
    Operator.EQ: _compare(lambda observed, threshold: observed == threshold),
    Operator.IS_TRUE: lambda observed, _threshold: observed is True,
}


@dataclass(frozen=True)
class CriterionResult:
    metric: Metric
    operator: Operator
    threshold: Decimal | None
    observed: Observed
    status: CriterionStatus

    @property
    def passed(self) -> bool:
        return self.status in PASSING


@dataclass(frozen=True)
class GraduationResult:
    eligible: bool
    survey_round: SurveyRound | None
    criteria: tuple[CriterionResult, ...]

    def as_json(self) -> dict[str, Any]:
        """A JSON-safe snapshot for GraduationRecord.result; money as strings."""

        def text(value: Observed) -> str | bool | None:
            return str(value) if isinstance(value, Decimal) else value

        return {
            "eligible": self.eligible,
            "survey_round": self.survey_round,
            "criteria": [
                {
                    "metric": c.metric.value,
                    "operator": c.operator.value,
                    "threshold": text(c.threshold),
                    "observed": text(c.observed),
                    "status": c.status.value,
                }
                for c in self.criteria
            ],
        }


def gather_facts(household: Household) -> HouseholdFacts:
    """Read the latest survey and the live business and savings-group flags (three queries)."""
    surveys = list(OutcomeSurvey.objects.filter(household=household))
    latest = max(surveys, key=lambda s: ROUND_ORDER[SurveyRound(s.round)], default=None)
    has_active_business = BusinessOwner.objects.filter(
        participant__household=household, business__status=BusinessStatus.ACTIVE
    ).exists()
    is_member = SavingsGroupMembership.objects.filter(
        participant__household=household, left_on__isnull=True
    ).exists()
    return HouseholdFacts(latest, has_active_business, is_member)


def _judge(criterion: GraduationCriterion, facts: HouseholdFacts) -> CriterionResult:
    metric, operator = Metric(criterion.metric), Operator(criterion.operator)
    observed = METRICS[metric](facts)
    if observed is None:
        # An empty children_in_school on an existing survey means "no school-age children".
        applicable = not (metric == Metric.CHILDREN_IN_SCHOOL and facts.survey is not None)
        status = CriterionStatus.MISSING if applicable else CriterionStatus.NOT_APPLICABLE
    elif OPERATORS[operator](observed, criterion.value):
        status = CriterionStatus.PASS
    else:
        status = CriterionStatus.FAIL
    return CriterionResult(metric, operator, criterion.value, observed, status)


def evaluate_household(household: Household) -> GraduationResult:
    """Judge a household against its programme's active criteria. Reads only; never writes.

    Eligible only if there is at least one active criterion and every one passes.
    """
    facts = gather_facts(household)
    criteria = GraduationCriterion.objects.filter(
        programme_id=household.programme_id, is_active=True
    ).order_by("metric", "created_at")
    results = tuple(_judge(criterion, facts) for criterion in criteria)
    return GraduationResult(
        eligible=bool(results) and all(r.passed for r in results),
        survey_round=SurveyRound(facts.survey.round) if facts.survey else None,
        criteria=results,
    )


GRADUATING_FROM = (ParticipantStatus.ENROLLED, ParticipantStatus.ACTIVE)


@transaction.atomic
def graduate_household(*, household: Household, triggered_by: User) -> GraduationRecord:
    """Graduate an eligible household and record who did it, with the evidence.

    Requires GRADUATE_HOUSEHOLD (PermissionDenied otherwise). Refuses a household that has
    already graduated, is not eligible, or has no enrolled or active participant. Exited
    participants keep their status.
    """
    require(triggered_by, household.programme, Capability.GRADUATE_HOUSEHOLD)
    household = Household.objects.select_for_update().get(pk=household.pk)
    if GraduationRecord.objects.filter(household=household).exists():
        raise ValidationError(_("This household has already graduated."), code="graduated")
    result = evaluate_household(household)
    if not result.eligible:
        raise ValidationError(
            _("This household does not meet the graduation criteria."), code="not_eligible"
        )
    participants = list(Participant.objects.filter(household=household, status__in=GRADUATING_FROM))
    if not participants:
        raise ValidationError(
            _("No enrolled or active participant in this household can graduate."),
            code="no_participant",
        )
    # The audit entries name the user even when this runs outside a web request.
    with set_actor(triggered_by):
        for participant in participants:  # save() one by one so each change is audit-logged
            participant.status = ParticipantStatus.GRADUATED
            participant.save(update_fields=["status", "updated_at"])
        record = GraduationRecord.objects.create(
            household=household,
            triggered_by=triggered_by,
            graduated_at=timezone.now(),
            result=result.as_json(),
        )
    logger.info("Household %s graduated (%s participants)", household.code, len(participants))
    return record
