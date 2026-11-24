"""Graduation criteria and results per cohort (wireframes 10 and M11, ADR 0012, ADR 0016)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, QueryDict
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods

from apps.core.models import Programme
from apps.core.permissions import Capability
from apps.monitoring.graduation import graduate_household
from apps.monitoring.models import GraduationCriterion, Metric, Operator, SurveyRound
from apps.monitoring.selectors import (
    CohortOption,
    active_criteria,
    cohort_evaluations_for_user,
    cohort_options_for_user,
    default_cohort,
)
from apps.participants.models import Cohort
from apps.participants.selectors import households_for_user

from ..access import access
from .common import paginate, render_page

# Column headers on board 10.
SHORT_LABELS: dict[Metric, str | Promise] = {
    Metric.MONTHLY_INCOME: _("Income"),
    Metric.MONTHLY_SAVINGS: _("Savings"),
    Metric.ASSET_VALUE: _("Assets"),
    Metric.FOOD_SECURE: _("Food"),
    Metric.CHILDREN_IN_SCHOOL: _("School"),
    Metric.HAS_ACTIVE_BUSINESS: _("Business"),
    Metric.IS_SAVINGS_GROUP_MEMBER: _("BSG"),
}
# Criterion card titles on board 10 ("Income ≥ KES 6,000", "Food secure", ...).
CARD_LABELS: dict[Metric, str | Promise] = {
    Metric.MONTHLY_INCOME: _("Income"),
    Metric.MONTHLY_SAVINGS: _("Savings"),
    Metric.ASSET_VALUE: _("Assets"),
    Metric.FOOD_SECURE: _("Food secure"),
    Metric.CHILDREN_IN_SCHOOL: _("Children in school"),
    Metric.HAS_ACTIVE_BUSINESS: _("Has active business"),
    Metric.IS_SAVINGS_GROUP_MEMBER: _("BSG member"),
}
MONEY_METRICS = {Metric.MONTHLY_INCOME, Metric.MONTHLY_SAVINGS, Metric.ASSET_VALUE}
SIGNS = {Operator.GTE: "≥", Operator.LTE: "≤", Operator.EQ: "="}
STAGES: dict[SurveyRound | None, str | Promise] = {
    SurveyRound.ENDLINE: _("endline done"),
    SurveyRound.MIDLINE: _("midline"),
    SurveyRound.BASELINE: _("baseline"),
    None: _("no surveys yet"),
}


def _number(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


def criterion_label(criterion: GraduationCriterion, programme: Programme) -> str:
    """A criterion in words, e.g. "Income ≥ KES 6,000" or "Food secure"."""
    metric, operator = Metric(criterion.metric), Operator(criterion.operator)
    title = str(CARD_LABELS[metric])
    if operator == Operator.IS_TRUE or criterion.value is None:
        return title
    amount = _number(criterion.value)
    if metric in MONEY_METRICS:
        amount = f"{programme.currency} {amount}"
    return f"{title} {SIGNS[operator]} {amount}"


def _cohort_label(option: CohortOption) -> str:
    return f"{option.cohort.name} ({STAGES[option.latest_round]})"


def _selected_cohort(request: HttpRequest, options: list[CohortOption]) -> Cohort | None:
    wanted = request.GET.get("cohort", "")
    if not wanted:
        return default_cohort(options)
    return next((o.cohort for o in options if str(o.cohort.pk) == wanted), None)


def _graduate(request: HttpRequest, code: str, user: Any, programme: Programme) -> HttpResponse:
    """Graduate each selected household separately; report how many worked and how many not."""
    in_scope = households_for_user(user, programme)
    done = refused = 0
    # The table and the phone list carry the same checkbox; count each household once.
    for raw in dict.fromkeys(request.POST.getlist("household")):
        try:
            household = in_scope.filter(pk=UUID(raw)).first()
        except ValueError:
            household = None
        if household is None:
            refused += 1
            continue
        try:
            with transaction.atomic():
                graduate_household(household=household, triggered_by=user)
        except ValidationError:
            refused += 1
        else:
            done += 1
    query = QueryDict(mutable=True)
    for key in ("cohort", "meets", "page"):
        if request.POST.get(key):
            query[key] = request.POST[key]
    query["done"] = str(done)
    if refused:
        query["refused"] = str(refused)
    return redirect(f"{reverse('dashboard:graduation', args=[code])}?{query.urlencode()}")


@login_required
@require_http_methods(["GET", "POST"])
def graduation(request: HttpRequest, code: str) -> HttpResponse:
    """Active criteria, per-household results for one cohort, and bulk graduation (board 10)."""
    acc = access(request, code, Capability.GRADUATE_HOUSEHOLD, active="graduation")
    user = acc.membership.user
    if request.method == "POST":
        return _graduate(request, code, user, acc.programme)

    options = cohort_options_for_user(user, acc.programme)
    cohort = _selected_cohort(request, options)
    if cohort is None and request.GET.get("cohort"):
        raise Http404
    criteria = active_criteria(acc.programme)
    evaluations = cohort_evaluations_for_user(user, acc.programme, cohort) if cohort else []
    meets_only = request.GET.get("meets") == "1"
    shown = [e for e in evaluations if e.result.eligible] if meets_only else evaluations
    page = paginate(request, shown)  # type: ignore[arg-type]
    current = next((o for o in options if cohort and o.cohort.pk == cohort.pk), None)
    context = {
        "page_title": _("Graduation"),
        "options": [(o, _cohort_label(o)) for o in options],
        "cohort": cohort,
        "stage": STAGES[current.latest_round] if current else "",
        "criteria": [
            {
                "code": f"{c.metric} · {c.operator}",
                "label": criterion_label(c, acc.programme),
                "short": SHORT_LABELS[Metric(c.metric)],
            }
            for c in criteria
        ],
        "evaluations": evaluations,
        "total": len(evaluations),
        "meeting": sum(1 for e in evaluations if e.result.eligible),
        "meets_only": meets_only,
        "page": page,
        "graduatable": sum(1 for e in page if e.can_graduate),
        "done": _count(request.GET.get("done")),
        "refused": _count(request.GET.get("refused")),
        "admin_url": reverse("admin:monitoring_graduationcriterion_changelist"),
    }
    return render_page(request, acc, "dashboard/graduation/page.html", context)


def _count(raw: str | None) -> int:
    try:
        return max(0, int(raw or 0))
    except ValueError:
        return 0
