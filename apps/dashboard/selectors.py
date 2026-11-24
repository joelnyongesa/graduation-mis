"""Read queries for the dashboard overview and aggregates (SPEC.md §12, ADR 0015, ADR 0016).

Record pages reuse the apps' `*_for_user` selectors. This module adds the figures that span apps:
the overview (wireframe 03, M03) and the Government Viewer aggregates (12, M13). Every figure is
limited to the user's scope (Field Mentors: their areas). For Government Viewers small counts are
suppressed (ADR 0011): 1–4 is shown as "<5", with secondary suppression in tables.

Graduation rate: the share of a cohort's participants who have graduated (ADR 0012: reports read
graduation records, not live evaluations). A cohort counts as *evaluated* once any of its households
has an endline survey or a graduation record; unevaluated cohorts show "n/a".
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Count, Q, QuerySet, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from apps.core.models import Programme, ProgrammeMembership, Role
from apps.core.permissions import AGGREGATE_ONLY_ROLES, Capability, capabilities_of, require
from apps.core.selectors import scope_to_membership
from apps.core.suppression import SUPPRESSION_THRESHOLD, suppress
from apps.livelihoods.models import (
    Business,
    BusinessStatus,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroupMembership,
)
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey, SurveyRound
from apps.participants.models import Cohort, Household, Participant, ParticipantStatus

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from apps.core.models import User

# Bars use a share of the plot height so the value label above the tallest bar still fits.
BAR_SCALE = Decimal("0.82")
MONTHS_SHOWN = 6
NO_VISIT_DAYS = 30
DUE_SOON_DAYS = 30


@dataclass(frozen=True)
class Figure:
    """A count that may be hidden. `value` is None when suppressed."""

    value: int | None

    @property
    def suppressed(self) -> bool:
        return self.value is None


@dataclass(frozen=True)
class CohortRow:
    cohort: str
    participants: Figure
    graduated: Figure
    rate: Decimal | None  # percent, one decimal; None when hidden or not evaluated
    id: UUID | None = None
    start_date: dt.date | None = None
    end_date: dt.date | None = None
    evaluated: bool = True


@dataclass(frozen=True)
class Bar:
    """One CSS bar: label above it, height as a percentage of the plot, tooltip text."""

    label: str
    value: str
    height: str
    tip: str
    delay: str


@dataclass(frozen=True)
class Overview:
    participants: Figure
    active_businesses: Figure
    savings_total: Decimal | None  # None when the scope is too small to show money totals
    disbursed_total: Decimal | None
    cohorts: tuple[CohortRow, ...]
    aggregate_only: bool
    households: int = 0
    cohort_count: int = 0
    struggling: int = 0
    groups: int = 0
    tranches: int = 0
    rate: Decimal | None = None
    rate_note: str | Promise = ""
    grad_bars: tuple[Bar, ...] = ()
    month_bars: tuple[Bar, ...] = ()
    not_evaluated: tuple[str, ...] = ()
    selected_cohort: Cohort | None = None


def _small(n: int) -> bool:
    return 0 < n < SUPPRESSION_THRESHOLD


def _count(n: int, *, aggregate_only: bool) -> Figure:
    return Figure(None if aggregate_only and _small(n) else n)


def _rate(graduated: int, total: int) -> Decimal | None:
    if not total:
        return None
    return (Decimal(graduated) * 100 / Decimal(total)).quantize(Decimal("0.1"))


def _cohort_row(name: str, total: int, graduated: int, *, aggregate_only: bool) -> CohortRow:
    """Hide the cohort size if small, and the graduate count if it or its complement is small
    (otherwise "3 of 20 graduated" or "17 of 20" would single people out)."""
    hide_total = aggregate_only and _small(total)
    hide_graduated = aggregate_only and (
        hide_total or _small(graduated) or _small(total - graduated)
    )
    return CohortRow(
        cohort=name,
        participants=Figure(None if hide_total else total),
        graduated=Figure(None if hide_graduated else graduated),
        rate=None if hide_graduated else _rate(graduated, total),
    )


def scoped_participants(membership: ProgrammeMembership) -> QuerySet[Participant]:
    """Participants in the membership's scope (any status)."""
    participants = Participant.objects.filter(household__programme=membership.programme)
    return scope_to_membership(participants, membership, area_field="household__area")


def scoped_businesses(membership: ProgrammeMembership) -> QuerySet[Business]:
    """Businesses in scope, without duplicates from the owner join."""
    businesses = Business.objects.filter(programme=membership.programme)
    scoped = scope_to_membership(businesses, membership, area_field="owners__household__area")
    return Business.objects.filter(pk__in=scoped.values("pk"))


def evaluated_cohort_ids(programme: Programme) -> set[UUID]:
    """Cohorts with any endline survey or graduation record (see the module docstring)."""
    with_endline = OutcomeSurvey.objects.filter(
        household__programme=programme, round=SurveyRound.ENDLINE
    ).values_list("household__participants__cohort", flat=True)
    with_records = GraduationRecord.objects.filter(household__programme=programme).values_list(
        "household__participants__cohort", flat=True
    )
    return {c for c in [*with_endline, *with_records] if c is not None}


def _today(programme: Programme) -> dt.date:
    return timezone.localdate(timezone=ZoneInfo(programme.timezone))


def _month_starts(today: dt.date, count: int) -> list[dt.date]:
    year, month = today.year, today.month
    starts = []
    for _i in range(count):
        starts.append(dt.date(year, month, 1))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(starts))


def _grad_bars(rows: tuple[CohortRow, ...]) -> tuple[Bar, ...]:
    bars = []
    for i, row in enumerate(rows):
        if not row.evaluated:
            bars.append(Bar(row.cohort, "n/a", "0%", str(_("No endline survey yet")), "0s"))
            continue
        if row.rate is None:
            bars.append(Bar(row.cohort, "—", "0%", str(_("Hidden: small group")), "0s"))
            continue
        pct = int(row.rate.quantize(Decimal("1")))
        bars.append(
            Bar(
                row.cohort,
                f"{pct}%",
                f"{(row.rate * BAR_SCALE).quantize(Decimal('0.1'))}%",
                str(_("%(rate)s%% graduated") % {"rate": pct}),
                f"{i * 0.08:.2f}s",
            )
        )
    return tuple(bars)


def _month_bars(disbursements: QuerySet[Disbursement], programme: Programme) -> tuple[Bar, ...]:
    starts = _month_starts(_today(programme), MONTHS_SHOWN)
    totals = {
        row["month"]: row["total"]
        for row in disbursements.filter(disbursed_on__gte=starts[0])
        .annotate(month=TruncMonth("disbursed_on"))
        .values("month")
        .annotate(total=Sum("amount"))
    }
    values = [Decimal(totals.get(s) or 0) for s in starts]
    peak = max(values) if any(values) else Decimal(1)
    bars = []
    for i, (start, value) in enumerate(zip(starts, values, strict=True)):
        thousands = int((value / 1000).quantize(Decimal("1")))
        bars.append(
            Bar(
                date_format(start, "M"),
                f"{thousands:,}",
                f"{(value / peak * 100 * BAR_SCALE).quantize(Decimal('0.1'))}%",
                f"{programme.currency} {value:,.0f}",
                f"{i * 0.06:.2f}s",
            )
        )
    return tuple(bars)


def overview_for_user(
    user: User | AnonymousUser, programme: Programme, *, cohort: Cohort | None = None
) -> Overview:
    """The overview figures (§12, wireframe 03). Requires VIEW_DASHBOARD; raises PermissionDenied.

    `cohort` narrows every figure to one cohort. Callers must not offer it to Government Viewers
    (ADR 0015: no subset filters for aggregate-only roles).
    """
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    aggregate_only = Role(membership.role) in AGGREGATE_ONLY_ROLES
    participants = scoped_participants(membership)
    businesses = scoped_businesses(membership)
    savings = scope_to_membership(
        SavingsEntry.objects.filter(group__programme=programme, entry_type=SavingsEntryType.SAVING),
        membership,
        area_field="group__area",
    )
    if cohort is not None:
        participants = participants.filter(cohort=cohort)
        businesses = businesses.filter(owners__cohort=cohort).distinct()
        savings = savings.filter(member__cohort=cohort)
    disbursements = Disbursement.objects.filter(business__in=businesses)

    evaluated = evaluated_cohort_ids(programme)
    cohort_rows = (
        participants.values("cohort", "cohort__name", "cohort__start_date", "cohort__end_date")
        .annotate(
            total=Count("pk"),
            graduated=Count("pk", filter=Q(status=ParticipantStatus.GRADUATED)),
        )
        .order_by("cohort__start_date", "cohort__name")
    )
    rows = []
    for r in cohort_rows:
        base = _cohort_row(
            r["cohort__name"], r["total"], r["graduated"], aggregate_only=aggregate_only
        )
        is_evaluated = r["cohort"] in evaluated
        rows.append(
            CohortRow(
                cohort=base.cohort,
                participants=base.participants,
                graduated=base.graduated,
                rate=base.rate if is_evaluated else None,
                id=r["cohort"],
                start_date=r["cohort__start_date"],
                end_date=r["cohort__end_date"],
                evaluated=is_evaluated,
            )
        )
    cohorts = tuple(rows)

    total = participants.count()
    evaluated_rows = [r for r in cohort_rows if r["cohort"] in evaluated]
    eval_total = sum(r["total"] for r in evaluated_rows)
    eval_grad = sum(r["graduated"] for r in evaluated_rows)
    rate = _rate(eval_grad, eval_total)
    if aggregate_only and (_small(eval_grad) or _small(eval_total - eval_grad)):
        rate = None
    if not evaluated_rows:
        rate_note: str | Promise = _("Not evaluated yet")
    elif cohort is not None:
        rate_note = _("From graduation records")
    else:
        rate_note = _("Cohorts with endline only")

    show_money = not (aggregate_only and total < SUPPRESSION_THRESHOLD)
    savings_total = savings.aggregate(total=Sum("amount"))["total"]
    disbursed_total = disbursements.aggregate(total=Sum("amount"))["total"]
    groups = (
        SavingsGroupMembership.objects.filter(
            group__programme=programme, left_on__isnull=True, participant__in=participants
        )
        .values("group")
        .distinct()
        .count()
    )
    return Overview(
        participants=_count(total, aggregate_only=aggregate_only),
        active_businesses=_count(
            businesses.filter(status=BusinessStatus.ACTIVE).count(), aggregate_only=aggregate_only
        ),
        savings_total=(savings_total or Decimal("0")) if show_money else None,
        disbursed_total=(disbursed_total or Decimal("0")) if show_money else None,
        cohorts=cohorts,
        aggregate_only=aggregate_only,
        households=participants.values("household").distinct().count(),
        cohort_count=len(cohorts),
        struggling=businesses.filter(status=BusinessStatus.STRUGGLING).count(),
        groups=groups,
        tranches=disbursements.count(),
        rate=rate,
        rate_note=rate_note,
        grad_bars=_grad_bars(cohorts),
        month_bars=_month_bars(disbursements, programme),
        not_evaluated=tuple(r.cohort for r in cohorts if not r.evaluated),
        selected_cohort=cohort,
    )


# --- needs attention (wireframe 03 and M03)


@dataclass(frozen=True)
class Attention:
    kind: str  # "rejected", "struggling" or "surveys"
    count: int
    title: str | Promise
    detail: str | Promise
    badge: str | Promise
    badge_class: str
    url_name: str
    query: str
    phone_title: str | Promise = ""
    phone_detail: str | Promise = ""


def _due_round(cohort: Cohort, today: dt.date) -> tuple[SurveyRound, dt.date] | None:
    """The survey round due for a cohort and its due date, or None if none is due yet.

    Rule (from the wireframe text "missing midline survey · due 30 Nov 2026"): baseline is due 30
    days after the cohort starts, midline halfway through, endline on its end date. The round shown
    is the latest one due within the next DUE_SOON_DAYS days.
    """
    midpoint = cohort.start_date + (cohort.end_date - cohort.start_date) / 2
    schedule = [
        (SurveyRound.BASELINE, cohort.start_date + dt.timedelta(days=30)),
        (SurveyRound.MIDLINE, midpoint),
        (SurveyRound.ENDLINE, cohort.end_date),
    ]
    horizon = today + dt.timedelta(days=DUE_SOON_DAYS)
    due = [item for item in schedule if item[1] <= horizon]
    return due[-1] if due else None


def needs_attention(
    user: User | AnonymousUser, programme: Programme, *, cohort: Cohort | None = None
) -> list[Attention]:
    """The "Needs attention" list: only items with something to act on (wireframe 03).

    1. Rejected Kobo submissions in the last 24 h — Programme Admins only (they run support).
    2. Businesses marked struggling, and how many have had no mentor visit in 30 days.
    3. Households of an in-progress cohort missing the survey round that is due (see
       `_due_round`); the cohort with the most missing is shown.
    """
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    caps = capabilities_of(membership)
    items: list[Attention] = []
    today = _today(programme)

    if Capability.EDIT_PROGRAMME_CONFIG in caps:
        from apps.integrations.kobo.models import SubmissionStatus
        from apps.integrations.kobo.selectors import submissions_for_user

        rejected = list(
            submissions_for_user(user, programme)
            .filter(
                status=SubmissionStatus.REJECTED,
                created_at__gte=timezone.now() - dt.timedelta(hours=24),
            )
            .values_list("form_slug", flat=True)
        )
        if rejected:
            forms = sorted(set(rejected))
            where = forms[0] if len(forms) == 1 else _("%(n)d forms") % {"n": len(forms)}
            items.append(
                Attention(
                    "rejected",
                    len(rejected),
                    _("%(n)d rejected Kobo submissions") % {"n": len(rejected)},
                    _("%(where)s form · last 24 h") % {"where": where},
                    _("Rejected"),
                    "b-red",
                    "dashboard:submissions",
                    "status=rejected",
                    _("Rejected Kobo submissions"),
                    _("%(where)s · last 24 h") % {"where": where},
                )
            )

    businesses = scoped_businesses(membership)
    if cohort is not None:
        businesses = businesses.filter(owners__cohort=cohort).distinct()
    struggling = businesses.filter(status=BusinessStatus.STRUGGLING)
    n_struggling = struggling.count()
    if n_struggling:
        cutoff = today - dt.timedelta(days=NO_VISIT_DAYS)
        visited = MentorVisit.objects.filter(
            business__in=struggling, visited_on__gte=cutoff
        ).values("business")
        no_visit = struggling.exclude(pk__in=visited).count()
        items.append(
            Attention(
                "struggling",
                n_struggling,
                _("%(n)d businesses marked struggling") % {"n": n_struggling},
                _("No mentor visit in 30 days for %(m)d of them") % {"m": no_visit},
                _("Struggling"),
                "b-amber",
                "dashboard:businesses",
                "status=struggling",
                _("Businesses struggling"),
                _("%(m)d without a visit in 30 days") % {"m": no_visit},
            )
        )

    cohorts = Cohort.objects.filter(
        programme=programme, start_date__lte=today, end_date__gte=today
    ).order_by("-start_date")
    if cohort is not None:
        cohorts = cohorts.filter(pk=cohort.pk)
    households = scope_to_membership(
        Household.objects.filter(programme=programme), membership, area_field="area"
    )
    best: tuple[int, Cohort, SurveyRound, dt.date] | None = None
    for c in cohorts:
        due = _due_round(c, today)
        if due is None:
            continue
        survey_round, due_on = due
        in_cohort = households.filter(participants__cohort=c).distinct()
        missing = in_cohort.exclude(
            pk__in=OutcomeSurvey.objects.filter(round=survey_round).values("household")
        ).count()
        if missing and (best is None or missing > best[0]):
            best = (missing, c, survey_round, due_on)
    if best is not None:
        missing, c, survey_round, due_on = best
        overdue = due_on < today
        items.append(
            Attention(
                "surveys",
                missing,
                _("%(n)d households missing %(round)s survey")
                % {"n": missing, "round": str(SurveyRound(survey_round).label).lower()},
                _("Cohort %(cohort)s · due %(date)s")
                % {"cohort": c.name, "date": date_format(due_on, "j M Y")},
                _("Overdue") if overdue else _("Due soon"),
                "b-amber" if overdue else "b-gray",
                "dashboard:households",
                f"cohort={c.pk}",
                _("%(round)s surveys missing") % {"round": SurveyRound(survey_round).label},
                _("Cohort %(cohort)s · due %(date)s")
                % {"cohort": c.name, "date": date_format(due_on, "j M Y")},
            )
        )
    return items


# --- Government Viewer aggregates (wireframe 12, M13)


@dataclass(frozen=True)
class AggregateRow:
    label: str
    enrolled: Figure
    businesses: Figure
    graduated: Figure
    rate: Decimal | None


@dataclass(frozen=True)
class Aggregates:
    participants: Figure
    active_businesses: Figure
    savings_total: Decimal | None
    rate: Decimal | None
    group: str
    group_label: str
    groups: tuple[tuple[str, str], ...]  # (value, label) options for "Group by"
    rows: tuple[AggregateRow, ...]
    aggregate_only: bool


def group_options(programme: Programme) -> list[tuple[str, str]]:
    """ "Group by" choices: the programme's second and third admin levels, then cohort."""
    levels = programme.admin_level_names
    options = [(f"level{i}", levels[i]) for i in (1, 2) if i < len(levels)]
    if not options and levels:
        options = [("level0", levels[0])]
    options.append(("cohort", str(_("Cohort"))))
    return options


def _group_path(programme: Programme, group: str, *, prefix: str) -> str:
    """Field path from a participant (prefix "") or business owner to the grouping label."""
    if group == "cohort":
        return f"{prefix}cohort__name"
    level = int(group.removeprefix("level"))
    depth = len(programme.admin_level_names) - 1 - level
    return f"{prefix}household__area" + "__parent" * depth + "__name"


def aggregates_for_user(
    user: User | AnonymousUser, programme: Programme, *, group: str = ""
) -> Aggregates:
    """Programme totals and a full table grouped by area level or cohort (wireframe 12).

    Requires VIEW_DASHBOARD. Every grouping covers every participant in scope, so it selects no
    subset (ADR 0016). For aggregate-only roles, rows are suppressed with primary and secondary
    suppression on enrolment (ADR 0011); a visible row still hides small business and graduate
    counts, and the graduate count when its complement is small.
    """
    membership = require(user, programme, Capability.VIEW_DASHBOARD)
    aggregate_only = Role(membership.role) in AGGREGATE_ONLY_ROLES
    options = group_options(programme)
    values = [v for v, _label in options]
    group = group if group in values else values[0]
    group_label = dict(options)[group]

    participants = scoped_participants(membership)
    path = _group_path(programme, group, prefix="")
    counts = {
        str(r[path]): (r["n"], r["grad"])
        for r in participants.values(path)
        .annotate(n=Count("pk"), grad=Count("pk", filter=Q(status=ParticipantStatus.GRADUATED)))
        .order_by(path)
    }
    business_path = _group_path(programme, group, prefix="owners__")
    active = scoped_businesses(membership).filter(status=BusinessStatus.ACTIVE)
    biz = {
        str(r[business_path]): r["n"]
        for r in active.values(business_path).annotate(n=Count("pk", distinct=True))
    }

    hidden: set[str] = set()
    if aggregate_only:
        table = suppress({label: n for label, (n, _g) in counts.items()})
        hidden = {cell.label for cell in table.rows if cell.suppressed}
    rows = []
    for label, (n, grad) in counts.items():
        if label in hidden:
            rows.append(AggregateRow(label, Figure(None), Figure(None), Figure(None), None))
            continue
        hide_grad = aggregate_only and (_small(grad) or _small(n - grad))
        rows.append(
            AggregateRow(
                label,
                Figure(n),
                _count(biz.get(label, 0), aggregate_only=aggregate_only),
                Figure(None if hide_grad else grad),
                None if hide_grad else _rate(grad, n),
            )
        )

    overview = overview_for_user(user, programme)
    return Aggregates(
        participants=overview.participants,
        active_businesses=overview.active_businesses,
        savings_total=overview.savings_total,
        rate=overview.rate,
        group=group,
        group_label=group_label,
        groups=tuple(options),
        rows=tuple(rows),
        aggregate_only=aggregate_only,
    )


def dashboard_programmes_for_user(user: User | AnonymousUser) -> list[Programme]:
    """Active programmes where the user may see the dashboard, for the programme switcher."""
    if not user.is_authenticated or not user.is_active:
        return []
    memberships = ProgrammeMembership.objects.filter(
        user=user, programme__is_active=True
    ).select_related("programme")
    return sorted(
        (m.programme for m in memberships if Capability.VIEW_DASHBOARD in capabilities_of(m)),
        key=lambda p: p.name,
    )
