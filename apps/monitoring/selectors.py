"""Permission-scoped reads of mentor visits, surveys and graduation results (ADR 0010, 0012)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from django.db.models import QuerySet

from apps.core.models import Programme
from apps.core.permissions import Capability
from apps.core.selectors import membership_with, scope_to_membership
from apps.livelihoods.models import BusinessOwner, BusinessStatus, SavingsGroupMembership
from apps.participants.models import Cohort, Household
from apps.participants.selectors import households_for_user

from .graduation import (
    ROUND_ORDER,
    GraduationResult,
    HouseholdFacts,
    evaluate_household,
)
from .graduation import _judge as judge
from .models import (
    GraduationCriterion,
    GraduationRecord,
    MentorVisit,
    OutcomeSurvey,
    SurveyRound,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

RECORDS = Capability.VIEW_PARTICIPANT_NAMES


def mentor_visits_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[MentorVisit]:
    """Visits to the businesses the user may see."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return MentorVisit.objects.none()
    visits = MentorVisit.objects.filter(business__programme=programme).select_related(
        "business", "mentor"
    )
    return scope_to_membership(
        visits, membership, area_field="business__owners__household__area"
    ).distinct()


def outcome_surveys_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[OutcomeSurvey]:
    """Surveys of the households the user may see."""
    membership = membership_with(user, programme, RECORDS)
    if membership is None:
        return OutcomeSurvey.objects.none()
    surveys = OutcomeSurvey.objects.filter(household__programme=programme).select_related(
        "household"
    )
    return scope_to_membership(surveys, membership, area_field="household__area")


@dataclass(frozen=True)
class CohortOption:
    """A cohort and the furthest survey round any of its households has reached."""

    cohort: Cohort
    latest_round: SurveyRound | None


def cohort_options_for_user(user: User | AnonymousUser, programme: Programme) -> list[CohortOption]:
    """The programme's cohorts, newest first, each with its latest survey round (user's scope)."""
    households = households_for_user(user, programme)
    rounds: dict[UUID, SurveyRound] = {}
    rows = (
        OutcomeSurvey.objects.filter(household__in=households.values("pk"))
        .values_list("household__participants__cohort_id", "round")
        .distinct()
    )
    for cohort_id, survey_round in rows:
        if cohort_id is None:
            continue
        found = SurveyRound(survey_round)
        current = rounds.get(cohort_id)
        if current is None or ROUND_ORDER[found] > ROUND_ORDER[current]:
            rounds[cohort_id] = found
    cohorts = Cohort.objects.filter(programme=programme).order_by("-start_date", "-name")
    return [CohortOption(c, rounds.get(c.pk)) for c in cohorts]


def default_cohort(options: list[CohortOption]) -> Cohort | None:
    """The newest cohort with endline surveys; otherwise the newest cohort."""
    for option in options:
        if option.latest_round == SurveyRound.ENDLINE:
            return option.cohort
    return options[0].cohort if options else None


@dataclass(frozen=True)
class HouseholdEvaluation:
    """One household's graduation evaluation, for the cohort results table (board 10)."""

    household: Household
    name: str
    result: GraduationResult
    graduated: bool

    @property
    def can_graduate(self) -> bool:
        return self.result.eligible and not self.graduated

    @property
    def unmet(self) -> int:
        return sum(1 for c in self.result.criteria if not c.passed)


def cohort_evaluations_for_user(
    user: User | AnonymousUser, programme: Programme, cohort: Cohort
) -> list[HouseholdEvaluation]:
    """Evaluate every in-scope household of a cohort, in a fixed number of queries.

    Gives the same result as `evaluate_household` for each household (tested), but reads surveys,
    businesses, memberships, criteria and graduations once for the whole cohort.
    """
    households = list(
        households_for_user(user, programme)
        .filter(participants__cohort=cohort)
        .distinct()
        .prefetch_related("participants")
        .order_by("code")
    )
    ids = [h.pk for h in households]
    latest: dict[UUID, OutcomeSurvey] = {}
    for survey in OutcomeSurvey.objects.filter(household_id__in=ids):
        current = latest.get(survey.household_id)
        round_ = ROUND_ORDER[SurveyRound(survey.round)]
        if current is None or round_ > ROUND_ORDER[SurveyRound(current.round)]:
            latest[survey.household_id] = survey
    active_business = set(
        BusinessOwner.objects.filter(
            participant__household_id__in=ids, business__status=BusinessStatus.ACTIVE
        ).values_list("participant__household_id", flat=True)
    )
    members = set(
        SavingsGroupMembership.objects.filter(
            participant__household_id__in=ids, left_on__isnull=True
        ).values_list("participant__household_id", flat=True)
    )
    graduated = set(
        GraduationRecord.objects.filter(household_id__in=ids).values_list("household_id", flat=True)
    )
    criteria = active_criteria(programme)
    evaluations = []
    for household in households:
        newest = latest.get(household.pk)
        facts = HouseholdFacts(newest, household.pk in active_business, household.pk in members)
        results = tuple(judge(c, facts) for c in criteria)
        result = GraduationResult(
            eligible=bool(results) and all(r.passed for r in results),
            survey_round=SurveyRound(newest.round) if newest else None,
            criteria=results,
        )
        people = sorted(household.participants.all(), key=lambda p: p.code)
        name = f"{people[0].first_name} {people[0].last_name}" if people else household.code
        evaluations.append(HouseholdEvaluation(household, name, result, household.pk in graduated))
    return evaluations


def active_criteria(programme: Programme) -> list[GraduationCriterion]:
    """The programme's active criteria, in the order the engine judges them."""
    return list(
        GraduationCriterion.objects.filter(programme=programme, is_active=True).order_by(
            "metric", "created_at"
        )
    )


def graduation_result_for_user(
    user: User | AnonymousUser, programme: Programme, household_id: UUID | str
) -> GraduationResult | None:
    """The household's graduation evaluation, or None if the user may not see the household."""
    household = households_for_user(user, programme).filter(pk=household_id).first()
    return None if household is None else evaluate_household(household)
