"""Field Mentor home and the mentor visit form (wireframes 13 and 14; ADR 0016).

Both need RECORD_MENTOR_VISIT, which only Field Mentors hold, and list only businesses in the
mentor's areas (the scoped selector). The visit form is a plain POST form that works without
JavaScript; after saving it redirects (POST/redirect/GET) to the success screen.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.permissions import Capability
from apps.livelihoods.models import Business, BusinessStatus
from apps.livelihoods.selectors import businesses_for_user, with_business_facts
from apps.livelihoods.services import set_business_status
from apps.monitoring.models import CHECKLIST_LABELS, MentorVisit
from apps.monitoring.selectors import mentor_visits_for_user
from apps.monitoring.services import record_mentor_visit

from ..access import access, short_name
from ..forms_livelihoods import MentorVisitForm
from .common import render_page
from .livelihoods import LATE_AFTER_DAYS, planned_tranches

C = Capability
DUE_LIST_LENGTH = 10
# Greeting by country, as on board 13 ("Habari" for Kenya); English elsewhere.
GREETINGS = {"KE": "Habari"}


@login_required
@require_GET
def mentor_home(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.RECORD_MENTOR_VISIT, active="mentor")
    user = acc.membership.user
    today = timezone.localdate()
    businesses = with_business_facts(businesses_for_user(request.user, acc.programme))
    open_businesses = list(businesses.exclude(status=BusinessStatus.CLOSED))
    planned = planned_tranches(acc.programme)

    def days_since(b: Business) -> int:
        last: date = getattr(b, "last_visit", None) or b.start_date
        return (today - last).days

    due = sorted(open_businesses, key=days_since, reverse=True)[:DUE_LIST_LENGTH]
    rows = [
        {
            "business": b,
            "days": days_since(b),
            "late": days_since(b) > LATE_AFTER_DAYS,
            "pending_tranche": (
                getattr(b, "tranche_count", 0) + 1
                if acc.programme.seed_capital_tranche_amount is not None
                and getattr(b, "tranche_count", 0) < planned
                else None
            ),
        }
        for b in due
    ]
    first_name = user.full_name.split(" ")[0] if user.full_name else short_name("", user.email)
    context = {
        "page_title": _("Home"),
        "greeting": GREETINGS.get(acc.programme.country_code, _("Hello")),
        "first_name": first_name,
        "areas": list(acc.membership.areas.order_by("name").values_list("name", flat=True)),
        "visits_this_month": MentorVisit.objects.filter(
            mentor=user, visited_on__year=today.year, visited_on__month=today.month
        ).count(),
        "business_count": len(open_businesses),
        "rows": rows,
    }
    return render_page(request, acc, "dashboard/mentor/home.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def record_visit(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.RECORD_MENTOR_VISIT, active="visit")
    businesses = (
        businesses_for_user(request.user, acc.programme)
        .exclude(status=BusinessStatus.CLOSED)
        .order_by("name")
    )
    context: dict[str, object] = {"page_title": _("Mentor visit")}

    saved = request.GET.get("saved")
    if request.method == "GET" and saved:
        try:
            visit = (
                mentor_visits_for_user(request.user, acc.programme)
                .filter(pk=UUID(saved), mentor=acc.membership.user)
                .first()
            )
        except ValueError:
            visit = None
        if visit is not None:
            context["visit"] = visit
            return render_page(request, acc, "dashboard/mentor/visit_saved.html", context)

    initial: dict[str, object] = {"visited_on": timezone.localdate()}
    chosen = request.GET.get("business", "")
    if chosen:
        try:
            preset = businesses.filter(pk=UUID(chosen)).first()
        except ValueError:
            preset = None
        if preset is not None:
            initial |= {"business": preset, "status": preset.status}
    form = MentorVisitForm(
        request.POST if request.method == "POST" else None,
        businesses=businesses,
        initial=initial,
    )
    if request.method == "POST" and form.is_valid():
        business: Business = form.cleaned_data["business"]
        try:
            with transaction.atomic():
                visit = record_mentor_visit(
                    business=business,
                    mentor=acc.membership.user,
                    visited_on=form.cleaned_data["visited_on"],
                    checklist=form.checklist(),
                    notes=form.cleaned_data["notes"],
                )
                status = BusinessStatus(form.cleaned_data["status"])
                if status != business.status:
                    set_business_status(business, status)
        except ValidationError as error:
            for field, problems in error.message_dict.items():
                target = field if field in form.fields else None
                for problem in problems:
                    form.add_error(target, problem)
        else:
            url = reverse("dashboard:visit-new", args=[code])
            return redirect(f"{url}?saved={visit.pk}")
    context |= {
        "form": form,
        "answered": form.answered(),
        "total_items": len(CHECKLIST_LABELS),
    }
    return render_page(request, acc, "dashboard/mentor/visit_form.html", context)
