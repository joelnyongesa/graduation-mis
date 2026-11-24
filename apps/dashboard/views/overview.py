"""Overview (wireframe 03, M03) and Government Viewer aggregates (12, M13)."""

from __future__ import annotations

from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET

from apps.core.permissions import Capability
from apps.participants.models import Cohort

from ..access import access
from ..selectors import aggregates_for_user, needs_attention, overview_for_user
from .common import render_page


def _selected_cohort(request: HttpRequest, programme_id: UUID) -> Cohort | None:
    """The ?cohort= filter, if it names a cohort of this programme; otherwise none."""
    raw = request.GET.get("cohort", "")
    try:
        cohort_id = UUID(raw)
    except ValueError:
        return None
    return Cohort.objects.filter(pk=cohort_id, programme_id=programme_id).first()


@login_required
@require_GET
def overview(request: HttpRequest, code: str) -> HttpResponse:
    """Programme overview. Field Mentors start on their home page; Government Viewers see the
    aggregates page, which offers no subset filters (ADR 0015)."""
    acc = access(request, code, Capability.VIEW_DASHBOARD, active="overview")
    if acc.is_mentor:
        return redirect("dashboard:mentor-home", code=code)
    if acc.is_aggregate_only:
        return redirect("dashboard:aggregates", code=code)
    cohort = _selected_cohort(request, acc.programme.pk)
    data = overview_for_user(request.user, acc.programme, cohort=cohort)
    return render_page(
        request,
        acc,
        "dashboard/overview.html",
        {
            "page_title": _("Overview"),
            "overview": data,
            "attention": needs_attention(request.user, acc.programme, cohort=cohort),
            "cohort_options": Cohort.objects.filter(programme=acc.programme).order_by(
                "start_date", "name"
            ),
            "selected_cohort": cohort,
        },
    )


@login_required
@require_GET
def aggregates(request: HttpRequest, code: str) -> HttpResponse:
    """Programme totals and a table grouped by area level or cohort, with suppression."""
    acc = access(request, code, Capability.VIEW_DASHBOARD, active="overview")
    data = aggregates_for_user(request.user, acc.programme, group=request.GET.get("group", ""))
    return render_page(
        request,
        acc,
        "dashboard/aggregates.html",
        {"page_title": _("Programme aggregates"), "agg": data},
        partial="dashboard/overview/_aggregates_table.html",
    )
