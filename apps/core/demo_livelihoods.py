"""Synthetic livelihoods, monitoring and graduation data for the demo programmes (Phase 4).

Called by `demo.seed` inside its transaction, once per programme that has households but no
businesses yet. Everything goes through the normal services, so the demo obeys the same rules
as real data. Seeded random numbers make the result the same on every run.
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.livelihoods.models import (
    Business,
    BusinessOwner,
    BusinessStatus,
    BusinessType,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroup,
    SavingsGroupMembership,
)
from apps.livelihoods.services import (
    add_savings_group_member,
    form_savings_group,
    leave_savings_group,
    record_disbursement,
    record_savings_entry,
    register_business,
    set_business_status,
)
from apps.monitoring.graduation import evaluate_household, graduate_household
from apps.monitoring.models import (
    CHECKLIST_ITEMS,
    GraduationCriterion,
    GraduationRecord,
    MentorVisit,
    Metric,
    Operator,
    OutcomeSurvey,
    SurveyRound,
)
from apps.monitoring.services import (
    business_in_mentor_scope,
    record_mentor_visit,
    record_outcome_survey,
)
from apps.participants.models import Participant

from .demo_data import DEMO_LIVELIHOODS
from .models import AdminArea, Programme, User

GROUP_FORMED_ON = dt.date(2025, 3, 1)
WARD_LEVEL = 2  # both demo programmes have a ward-like third level


@dataclass
class LivelihoodsSummary:
    businesses: int = 0
    savings_groups: int = 0
    graduated: int = 0


def seed_programme(
    programme: Programme, name: str, *, recorder: User, mentor: User
) -> LivelihoodsSummary | None:
    """Add criteria, savings groups, businesses, visits, surveys and graduations.

    Returns None (and changes nothing but criteria) if the programme already has businesses.
    """
    config = DEMO_LIVELIHOODS[name]
    thresholds = _upsert_criteria(programme, config["criteria"])
    if Business.objects.filter(programme=programme).exists():
        return None
    rng = random.Random(f"graduation-mis-demo-{name}-livelihoods")  # noqa: S311 (synthetic data)
    today = timezone.localdate(timezone=ZoneInfo(programme.timezone))
    participants = list(
        Participant.objects.filter(household__programme=programme)
        .select_related("household__area__parent", "cohort")
        .order_by("code")
    )
    summary = LivelihoodsSummary()
    summary.savings_groups = _seed_savings_groups(programme, participants, config, rng, today)
    summary.businesses = _seed_businesses(programme, participants, config, rng, today, recorder)
    _seed_visits(programme, mentor, rng, today)
    _seed_surveys(participants, thresholds, rng, today)
    summary.graduated = _graduate(participants, recorder)
    return summary


def reset(programmes: Any) -> None:
    """Delete the Phase 4 demo records of `programmes`, children first."""
    GraduationRecord.objects.filter(household__programme__in=programmes).delete()
    MentorVisit.objects.filter(business__programme__in=programmes).delete()
    OutcomeSurvey.objects.filter(household__programme__in=programmes).delete()
    GraduationCriterion.objects.filter(programme__in=programmes).delete()
    SavingsEntry.objects.filter(group__programme__in=programmes).delete()
    SavingsGroupMembership.objects.filter(group__programme__in=programmes).delete()
    SavingsGroup.objects.filter(programme__in=programmes).delete()
    Disbursement.objects.filter(business__programme__in=programmes).delete()
    BusinessOwner.objects.filter(business__programme__in=programmes).delete()
    Business.objects.filter(programme__in=programmes).delete()


def _upsert_criteria(
    programme: Programme, criteria: list[tuple[str, str, int | None]]
) -> dict[str, Decimal]:
    thresholds = {}
    for metric, operator, value in criteria:
        amount = None if value is None else Decimal(value)
        GraduationCriterion.objects.get_or_create(
            programme=programme,
            metric=Metric(metric),
            operator=Operator(operator),
            defaults={"value": amount},
        )
        if amount is not None:
            thresholds[metric] = amount
    return thresholds


def _ward_of(participant: Participant) -> AdminArea:
    area = participant.household.area
    while area.level > WARD_LEVEL and area.parent is not None:
        area = area.parent
    return area


def _money(value: float) -> Decimal:
    return Decimal(int(value))


def _seed_savings_groups(
    programme: Programme,
    participants: list[Participant],
    config: dict[str, Any],
    rng: random.Random,
    today: dt.date,
) -> int:
    groups: dict[AdminArea, SavingsGroup] = {}
    low, high = config["saving_range"]
    for participant in participants:
        if rng.random() >= 0.85:  # most participants join their ward's group
            continue
        ward = _ward_of(participant)
        if ward not in groups:
            groups[ward] = form_savings_group(
                programme=programme,
                name=f"{ward.name} savings group",
                area=ward,
                formed_on=GROUP_FORMED_ON,
            )
        group = groups[ward]
        joined = max(GROUP_FORMED_ON, participant.cohort.start_date)
        membership = add_savings_group_member(
            group=group, participant=participant, joined_on=joined
        )
        left_on = joined + dt.timedelta(days=150)
        leaves = rng.random() < 0.05 and left_on <= today
        for month in (1, 2, 3):
            entry_date = joined + dt.timedelta(days=30 * month)
            if entry_date <= today and (not leaves or entry_date <= left_on):
                record_savings_entry(
                    group=group,
                    member=participant,
                    entry_type=SavingsEntryType.SAVING,
                    amount=_money(rng.randint(low, high)),
                    entry_date=entry_date,
                )
        if rng.random() < 0.2 and joined + dt.timedelta(days=100) <= min(today, left_on):
            loan = _money(high * 3)
            for entry_type, days in (
                (SavingsEntryType.LOAN_ISSUED, 45),
                (SavingsEntryType.LOAN_REPAID, 100),
            ):
                record_savings_entry(
                    group=group,
                    member=participant,
                    entry_type=entry_type,
                    amount=loan,
                    entry_date=joined + dt.timedelta(days=days),
                )
        if leaves:
            leave_savings_group(membership, left_on=left_on)
    return len(groups)


def _seed_businesses(
    programme: Programme,
    participants: list[Participant],
    config: dict[str, Any],
    rng: random.Random,
    today: dt.date,
    recorder: User,
) -> int:
    count, i = 0, 0
    while i < len(participants):
        owners = participants[i : i + rng.choice([1, 1, 2, 3])]
        i += len(owners)
        start = max(p.cohort.start_date for p in owners) + dt.timedelta(days=30)
        business = register_business(
            programme=programme,
            name=f"Business {owners[0].code}",
            type=rng.choice(list(BusinessType)),
            start_date=start,
            owners=owners,
        )
        count += 1
        for days in (0, 120):
            disbursed_on = start + dt.timedelta(days=days)
            if disbursed_on <= today:
                record_disbursement(
                    business=business,
                    amount=_money(config["tranche_amount"]),
                    disbursed_on=disbursed_on,
                    recorded_by=recorder,
                )
        roll = rng.random()
        if roll < 0.12:
            set_business_status(business, BusinessStatus.CLOSED)
        elif roll < 0.27:
            set_business_status(business, BusinessStatus.STRUGGLING)
    return count


def _seed_visits(programme: Programme, mentor: User, rng: random.Random, today: dt.date) -> None:
    for business in Business.objects.filter(programme=programme).order_by("code"):
        if not business_in_mentor_scope(business, mentor):
            continue
        for month in (1, 2, 3, 4):
            visited_on = business.start_date + dt.timedelta(days=30 * month)
            if visited_on <= today:
                record_mentor_visit(
                    business=business,
                    mentor=mentor,
                    visited_on=visited_on,
                    checklist={item: rng.random() < 0.75 for item in CHECKLIST_ITEMS},
                )


def _survey(
    participant: Participant,
    round: SurveyRound,
    conducted_on: dt.date,
    levels: tuple[float, float, float],
    food_secure: bool,
    rng: random.Random,
) -> None:
    income, savings, assets = levels
    record_outcome_survey(
        household=participant.household,
        round=round,
        conducted_on=conducted_on,
        monthly_income=_money(income),
        monthly_savings=_money(savings),
        asset_value=_money(assets),
        food_secure=food_secure,
        children_in_school=None if rng.random() < 0.2 else rng.random() < 0.85,
    )


def _seed_surveys(
    participants: list[Participant], t: dict[str, Decimal], rng: random.Random, today: dt.date
) -> None:
    inc, sav, ass = (
        float(t["monthly_income"]),
        float(t["monthly_savings"]),
        float(t["asset_value"]),
    )

    def scaled(low: float, high: float) -> tuple[float, float, float]:
        return (
            inc * rng.uniform(low, high),
            sav * rng.uniform(low, high),
            ass * rng.uniform(low, high),
        )

    for participant in participants:
        start, end = participant.cohort.start_date, participant.cohort.end_date
        rounds = [
            (
                SurveyRound.BASELINE,
                start + dt.timedelta(days=7),
                scaled(0.1, 0.6),
                rng.random() < 0.3,
            ),
            (
                SurveyRound.MIDLINE,
                start + dt.timedelta(days=270),
                scaled(0.6, 1.1),
                rng.random() < 0.6,
            ),
        ]
        success = rng.random() < 0.6
        endline_levels = scaled(1.0, 1.6) if success else scaled(0.7, 1.2)
        rounds.append((SurveyRound.ENDLINE, end, endline_levels, success or rng.random() < 0.5))
        for round, conducted_on, levels, food_secure in rounds:
            if conducted_on <= today:
                _survey(participant, round, conducted_on, levels, food_secure, rng)


def _graduate(participants: list[Participant], recorder: User) -> int:
    graduated = 0
    for participant in participants:
        household = participant.household
        if evaluate_household(household).eligible and not hasattr(household, "graduation_record"):
            graduate_household(household=household, triggered_by=recorder)
            graduated += 1
    return graduated
