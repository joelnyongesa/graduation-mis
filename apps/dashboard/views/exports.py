"""CSV downloads behind the "Export CSV" buttons (wireframes 03, 04, 07, 09, 10, 12).

Record exports need EXPORT_CSV (Programme Admin, M&E Officer); the aggregates export needs
EXPORT_AGGREGATES and is suppressed for Government Viewers. No export carries participant names,
national IDs or phone numbers: households and participants appear by code only (SPEC.md §8).
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from decimal import Decimal
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.db.models import Count, Max, Q, Sum
from django.http import Http404, HttpRequest, HttpResponse
from django.views.decorators.http import require_GET

from apps.core.permissions import Capability
from apps.livelihoods.models import (
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroupMembership,
)
from apps.livelihoods.selectors import businesses_for_user, savings_groups_for_user
from apps.monitoring.graduation import CriterionStatus, evaluate_household
from apps.monitoring.models import GraduationCriterion, GraduationRecord
from apps.participants.models import Cohort, ParticipantStatus
from apps.participants.selectors import households_for_user

from ..access import access
from ..selectors import aggregates_for_user, overview_for_user

SUPPRESSED = "<5"


def _csv(filename: str, header: list[str], rows: Iterable[Iterable[object]]) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(header)
    writer.writerows(rows)
    return response


def _cohort_param(request: HttpRequest, programme_id: UUID) -> Cohort | None:
    try:
        cohort_id = UUID(request.GET.get("cohort", ""))
    except ValueError:
        return None
    return Cohort.objects.filter(pk=cohort_id, programme_id=programme_id).first()


@login_required
@require_GET
def overview_csv(request: HttpRequest, code: str) -> HttpResponse:
    """The overview's cohorts table."""
    acc = access(request, code, Capability.EXPORT_CSV)
    data = overview_for_user(request.user, acc.programme)
    rows = (
        [
            c.cohort,
            c.start_date,
            c.end_date,
            c.participants.value,
            c.graduated.value if c.evaluated else "",
            c.rate if c.evaluated and c.rate is not None else "",
        ]
        for c in data.cohorts
    )
    header = ["cohort", "start_date", "end_date", "enrolled", "graduated", "graduation_rate"]
    return _csv(f"{acc.programme.code}-cohorts.csv", header, rows)


@login_required
@require_GET
def households_csv(request: HttpRequest, code: str) -> HttpResponse:
    """Households by code with area, size, score and participant counts. No names or IDs."""
    acc = access(request, code, Capability.EXPORT_CSV)
    households = (
        households_for_user(request.user, acc.programme)
        .annotate(
            participant_count=Count("participants"),
            graduated=Count(
                "participants", filter=Q(participants__status=ParticipantStatus.GRADUATED)
            ),
        )
        .order_by("code")
    )
    header = [
        "household_code",
        "area_code",
        "area_name",
        "size",
        "eligibility_score",
        "participants",
        "graduated",
    ]
    rows = (
        [
            h.code,
            h.area.code,
            h.area.name,
            h.size,
            h.eligibility_score,
            h.participant_count,
            h.graduated,
        ]  # fmt: skip
        for h in households
    )
    return _csv(f"{acc.programme.code}-households.csv", header, rows)


@login_required
@require_GET
def businesses_csv(request: HttpRequest, code: str) -> HttpResponse:
    """Businesses with status, owners count, tranches, seed capital and last visit."""
    acc = access(request, code, Capability.EXPORT_CSV)
    businesses = (
        businesses_for_user(request.user, acc.programme)
        .annotate(
            owner_count=Count("owners", distinct=True),
            tranches=Count("disbursements", distinct=True),
            last_visit=Max("mentor_visits__visited_on"),
        )
        .order_by("code")
    )
    totals = {
        row["business"]: row["total"]
        for row in Disbursement.objects.filter(business__in=businesses.values("pk"))
        .values("business")
        .annotate(total=Sum("amount"))
    }
    header = [
        "business_code",
        "name",
        "type",
        "status",
        "start_date",
        "owners",
        "tranches",
        "seed_capital_disbursed",
        "last_visit",
    ]
    rows = (
        [
            b.code,
            b.name,
            b.type,
            b.status,
            b.start_date,
            b.owner_count,
            b.tranches,
            totals.get(b.pk, Decimal("0")),
            b.last_visit or "",
        ]
        for b in businesses
    )
    return _csv(f"{acc.programme.code}-businesses.csv", header, rows)


_STATUS_CELL = {
    CriterionStatus.PASS: "Y",
    CriterionStatus.FAIL: "N",
    CriterionStatus.MISSING: "missing",
    CriterionStatus.NOT_APPLICABLE: "n/a",
}


@login_required
@require_GET
def graduation_csv(request: HttpRequest, code: str) -> HttpResponse:
    """One row per household: Y/N per active criterion and the result (wireframe 10)."""
    acc = access(request, code, Capability.EXPORT_CSV)
    cohort = _cohort_param(request, acc.programme.pk)
    households = households_for_user(request.user, acc.programme).order_by("code")
    if cohort is not None:
        households = households.filter(participants__cohort=cohort).distinct()
    criteria = list(
        GraduationCriterion.objects.filter(programme=acc.programme, is_active=True).order_by(
            "metric"
        )
    )
    graduated = set(
        GraduationRecord.objects.filter(household__in=households).values_list(
            "household_id", flat=True
        )
    )
    header = ["household_code", *[c.metric for c in criteria], "result"]
    only_meets = request.GET.get("meets") == "1"  # the page's "Only “meets all”" view

    def rows() -> Iterable[list[object]]:
        for household in households:
            result = evaluate_household(household)
            by_metric: dict[str, str] = {
                str(c.metric): _STATUS_CELL[c.status] for c in result.criteria
            }
            if household.pk in graduated:
                outcome = "graduated"
            elif result.eligible:
                outcome = "meets all"
            else:
                failed = sum(1 for c in result.criteria if c.status in _FAILING)
                outcome = f"{failed} not met"
            if only_meets and outcome != "meets all":
                continue
            yield [household.code, *[by_metric.get(c.metric, "") for c in criteria], outcome]

    suffix = f"-{cohort.name}" if cohort else ""
    return _csv(f"{acc.programme.code}-graduation{suffix}.csv", header, rows())


_FAILING = {CriterionStatus.FAIL, CriterionStatus.MISSING}


@login_required
@require_GET
def savings_group_csv(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    """A savings group's members by participant code, with saved amount and loan balance."""
    acc = access(request, code, Capability.EXPORT_CSV)
    group = savings_groups_for_user(request.user, acc.programme).filter(pk=pk).first()
    if group is None:
        raise Http404
    sums = {
        (row["member"], row["entry_type"]): row["total"]
        for row in SavingsEntry.objects.filter(group=group)
        .values("member", "entry_type")
        .annotate(total=Sum("amount"))
    }
    members = (
        SavingsGroupMembership.objects.filter(group=group)
        .select_related("participant")
        .order_by("participant__code")
    )

    def total(member_id: UUID, entry_type: SavingsEntryType) -> Decimal:
        return Decimal(sums.get((member_id, entry_type)) or 0)

    rows = (
        [
            m.participant.code,
            m.joined_on,
            m.left_on or "",
            total(m.participant_id, SavingsEntryType.SAVING),
            total(m.participant_id, SavingsEntryType.LOAN_ISSUED)
            - total(m.participant_id, SavingsEntryType.LOAN_REPAID),
        ]
        for m in members
    )
    header = ["participant_code", "joined_on", "left_on", "saved", "loan_balance"]
    return _csv(f"{acc.programme.code}-{group.code}-members.csv", header, rows)


@login_required
@require_GET
def aggregates_csv(request: HttpRequest, code: str) -> HttpResponse:
    """The aggregates table for the chosen grouping, suppressed for Government Viewers."""
    acc = access(request, code, Capability.EXPORT_AGGREGATES)
    data = aggregates_for_user(request.user, acc.programme, group=request.GET.get("group", ""))

    def cell(value: int | None) -> object:
        return SUPPRESSED if value is None else value

    rows = (
        [
            r.label,
            cell(r.enrolled.value),
            cell(r.businesses.value),
            cell(r.graduated.value),
            "" if r.rate is None else r.rate,
        ]
        for r in data.rows
    )
    header = [data.group_label.lower(), "enrolled", "active_businesses", "graduated", "rate"]
    return _csv(f"{acc.programme.code}-aggregates-{data.group}.csv", header, rows)
