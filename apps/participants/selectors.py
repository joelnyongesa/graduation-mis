"""Permission-scoped reads of households and participants (SPEC.md §7, ADR 0010).

Every function takes the requesting user and filters by programme and, for Field Mentors, by
their area subtrees. Government Viewers get no record-level data from here; they read aggregates.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any
from uuid import UUID

from django.db import models
from django.db.models import (
    Count,
    DecimalField,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    QuerySet,
    Subquery,
    Sum,
)
from django.utils.translation import gettext_lazy as _

from apps.core.masking import mask_value
from apps.core.models import AdminArea, Programme, Role
from apps.core.permissions import (
    AGGREGATE_ONLY_ROLES,
    Capability,
    has_capability,
    require,
)
from apps.core.selectors import area_subtree_q, membership_with, scope_to_membership
from apps.core.suppression import Cell, SuppressedTable, suppress

from .models import Cohort, Household, Participant, ParticipantIdentity

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User


def households_for_user(user: User | AnonymousUser, programme: Programme) -> QuerySet[Household]:
    """Households the user may see by name: none without VIEW_PARTICIPANT_NAMES."""
    membership = membership_with(user, programme, Capability.VIEW_PARTICIPANT_NAMES)
    if membership is None:
        return Household.objects.none()
    households = Household.objects.filter(programme=programme).select_related("area")
    return scope_to_membership(households, membership, area_field="area")


def participants_for_user(
    user: User | AnonymousUser, programme: Programme
) -> QuerySet[Participant]:
    """Participants the user may see by name: none without VIEW_PARTICIPANT_NAMES."""
    membership = membership_with(user, programme, Capability.VIEW_PARTICIPANT_NAMES)
    if membership is None:
        return Participant.objects.none()
    participants = Participant.objects.filter(household__programme=programme).select_related(
        "household", "household__area", "cohort"
    )
    return scope_to_membership(participants, membership, area_field="household__area")


def get_participant_for_user(
    user: User | AnonymousUser, programme: Programme, participant_id: UUID | str
) -> Participant | None:
    """One participant if the user may see it, else None (so views answer 404, not 403)."""
    return participants_for_user(user, programme).filter(pk=participant_id).first()


@dataclass(frozen=True)
class MaskedIdentity:
    """National ID and phone with all but the last three characters hidden."""

    national_id: str
    phone_number: str


def masked_identity_for_user(
    user: User | AnonymousUser, participant: Participant
) -> MaskedIdentity | None:
    """The participant's masked identity, or None without VIEW_IDENTITY_MASKED or no identity."""
    programme = participant.household.programme
    if not has_capability(user, programme, Capability.VIEW_IDENTITY_MASKED):
        return None
    identity = ParticipantIdentity.objects.filter(participant=participant).first()
    if identity is None:
        return None
    return MaskedIdentity(
        national_id=mask_value(identity.national_id),
        phone_number=mask_value(identity.phone_number),
    )


class Breakdown(models.TextChoices):
    """The ways participant counts can be grouped. Each maps to a fixed field path in code."""

    COHORT = "cohort", _("Cohort")
    SEX = "sex", _("Sex")
    STATUS = "status", _("Status")
    TOP_AREA = "top_area", _("Top-level area")


def _top_area_path(programme: Programme) -> str:
    # Households sit at the lowest level, so the top-level area is that many parents up.
    return "household__area" + "__parent" * (len(programme.admin_level_names) - 1) + "__name"


_BREAKDOWN_PATHS: dict[Breakdown, Callable[[Programme], str]] = {
    Breakdown.COHORT: lambda programme: "cohort__name",
    Breakdown.SEX: lambda programme: "sex",
    Breakdown.STATUS: lambda programme: "status",
    Breakdown.TOP_AREA: _top_area_path,
}


def _exact(counts: dict[str, int]) -> SuppressedTable:
    return SuppressedTable(
        rows=tuple(Cell(label=label, value=n, suppressed=False) for label, n in counts.items()),
        total=sum(counts.values()),
        total_suppressed=False,
    )


def participant_counts_for_user(
    user: User | AnonymousUser, programme: Programme, *, by: Breakdown | str
) -> SuppressedTable:
    """Participant counts grouped by `by`, within the user's scope (ADR 0011).

    Requires VIEW_DASHBOARD (raises PermissionDenied). Government Viewers get small-number
    suppression; other roles get exact counts. Raises ValueError for an unknown breakdown.
    """
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    path = _BREAKDOWN_PATHS[Breakdown(by)](programme)
    participants = scope_to_membership(
        Participant.objects.filter(household__programme=programme),
        membership,
        area_field="household__area",
    )
    rows = participants.values(path).annotate(n=Count("pk")).order_by(path)
    counts = {str(row[path]): row["n"] for row in rows}
    if Role(membership.role) in AGGREGATE_ONLY_ROLES:
        return suppress(counts)
    return _exact(counts)


# --- Household list and detail for the dashboard (wireframes 04, 05, M05, M06; ADR 0016).
# Livelihoods and monitoring import this app's models, so their models are imported inside the
# functions below to avoid a circular import.

ROUND_SEQUENCE = ("baseline", "midline", "endline")


def household_rows_for_user(
    user: User | AnonymousUser,
    programme: Programme,
    *,
    query: str = "",
    cohort_id: UUID | str | None = None,
    area: AdminArea | None = None,
    status: str = "",
) -> QuerySet[Household]:
    """Households in the user's scope with what the list shows prefetched, filtered.

    `query` matches the household code or a participant's first or last name. `area` matches the
    area and everything below it. `status` matches any participant's status.
    """
    rows = households_for_user(user, programme)
    if query:
        rows = rows.filter(
            Q(code__icontains=query)
            | Q(participants__first_name__icontains=query)
            | Q(participants__last_name__icontains=query)
        )
    if cohort_id:
        rows = rows.filter(participants__cohort_id=cohort_id)
    if area is not None:
        rows = rows.filter(area_subtree_q([area], field="area"))
    if status:
        rows = rows.filter(participants__status=status)
    return (
        rows.distinct()
        .prefetch_related(
            Prefetch(
                "participants",
                queryset=Participant.objects.select_related("cohort").order_by("created_at"),
            ),
            "outcome_surveys",
        )
        .order_by("code")
    )


def latest_survey(household: Household) -> Any:
    """The household's latest survey by round (endline, midline, baseline), from the prefetch."""
    surveys = list(household.outcome_surveys.all())
    return max(surveys, key=lambda s: ROUND_SEQUENCE.index(s.round), default=None)


def area_path(area: AdminArea) -> list[AdminArea]:
    """The area and its ancestors, top level first."""
    path: list[AdminArea] = []
    node: AdminArea | None = area
    while node is not None:
        path.append(node)
        node = node.parent
    return list(reversed(path))


@dataclass(frozen=True)
class EligibilityLine:
    question: str
    answer: str


def eligibility_lines(programme: Programme, answers: dict[str, Any]) -> list[EligibilityLine]:
    """Each eligibility answer with its question and option labels."""
    lines = []
    for q in programme.eligibility_questions.get("questions", []):
        value = answers.get(q["key"])
        if q["type"] == "boolean":
            shown = str(_("Yes")) if value else str(_("No"))
        else:
            shown = next((o["label"] for o in q["options"] if o["value"] == value), str(value))
        lines.append(EligibilityLine(question=q["label"], answer=shown))
    return lines


def max_eligibility_score(programme: Programme) -> int:
    """The highest score the programme's questions allow."""
    total = 0
    for q in programme.eligibility_questions.get("questions", []):
        if q["type"] == "boolean":
            total += q["points"]
        else:
            total += max((o["points"] for o in q["options"]), default=0)
    return total


@dataclass(frozen=True)
class SurveyRoundView:
    """One round on the household timeline: the survey, or when it is due."""

    round: str
    label: str
    survey: Any
    due: date | None


def survey_timeline(household: Household, cohort: Cohort | None) -> list[SurveyRoundView]:
    """Baseline, midline and endline. Rule for a missing round's due date (ADR 0016): baseline at
    the cohort's start, midline at the midpoint of its timeline, endline at its end."""
    from apps.monitoring.models import SurveyRound

    by_round = {s.round: s for s in household.outcome_surveys.all()}
    due: dict[str, date | None] = dict.fromkeys(ROUND_SEQUENCE)
    if cohort is not None:
        midpoint = cohort.start_date + (cohort.end_date - cohort.start_date) / 2
        due = {"baseline": cohort.start_date, "midline": midpoint, "endline": cohort.end_date}
    return [
        SurveyRoundView(r, str(SurveyRound(r).label), by_round.get(r), due[r])
        for r in ROUND_SEQUENCE
    ]


def household_businesses(household: Household) -> QuerySet[Any]:
    """Businesses owned by the household's participants, with owner and tranche counts."""
    from apps.livelihoods.models import Business

    return (
        Business.objects.filter(ownerships__participant__household=household)
        .annotate(
            owner_count=Count("ownerships", distinct=True),
            tranche_count=Count("disbursements", distinct=True),
        )
        .distinct()
        .order_by("code")
    )


def household_memberships(household: Household) -> QuerySet[Any]:
    """Savings-group memberships of the household's participants, with the group's open member
    count and what this member has saved in it."""
    from apps.livelihoods.models import SavingsEntry, SavingsEntryType, SavingsGroupMembership

    saved = (
        SavingsEntry.objects.filter(
            group=OuterRef("group"),
            member=OuterRef("participant"),
            entry_type=SavingsEntryType.SAVING,
        )
        .values("member")
        .annotate(total=Sum("amount"))
        .values("total")
    )
    members = (
        SavingsGroupMembership.objects.filter(group=OuterRef("group"), left_on__isnull=True)
        .values("group")
        .annotate(n=Count("pk"))
        .values("n")
    )
    return (
        SavingsGroupMembership.objects.filter(participant__household=household)
        .select_related("group")
        .annotate(
            saved=Subquery(saved, output_field=DecimalField(max_digits=14, decimal_places=2)),
            member_count=Subquery(members, output_field=IntegerField()),
        )
        .order_by("left_on", "-joined_on")
    )
