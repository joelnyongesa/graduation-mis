"""Businesses and savings groups (wireframes 07, 08, 09 and M08–M10; ADR 0016).

Reads go through the scoped selectors, so a Field Mentor only ever sees records in their areas and
gets 404 for anything else. Recording a tranche and changing a business's status need
RECORD_DISBURSEMENT (Programme Admin and M&E Officer): both are seed-capital management, and §7
has no separate row for business status.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q, QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from apps.core.models import AdminArea, Programme
from apps.core.permissions import Capability
from apps.livelihoods.models import (
    Business,
    BusinessStatus,
    SavingsEntry,
    SavingsGroup,
    SavingsGroupMembership,
)
from apps.livelihoods.selectors import (
    business_status_counts,
    businesses_for_user,
    disbursements_for_user,
    group_ledger,
    savings_groups_for_user,
    with_business_facts,
)
from apps.livelihoods.services import record_disbursement, set_business_status
from apps.monitoring.models import CHECKLIST_LABELS
from apps.monitoring.selectors import mentor_visits_for_user

from ..access import Access, access, short_name
from ..forms_livelihoods import BusinessFilterForm, StatusForm, TrancheForm
from .common import is_htmx, paginate, render_page

C = Capability
LIST_PAGE_SIZE = 12
LATE_AFTER_DAYS = 30
TYPE_ICONS = {"livestock", "retail", "agriculture", "services"}


# --- helpers shared with the mentor pages


def today_in(programme: Programme) -> date:
    return timezone.localdate()  # access() has activated the programme's timezone


def area_path(area: AdminArea | None, *, skip_lowest: bool = False) -> str:
    """ "Busia › Nambale › Nambale Township", top level first."""
    names: list[str] = []
    node = area
    while node is not None:
        names.append(node.name)
        node = node.parent
    names.reverse()
    if skip_lowest and len(names) > 1:
        names = names[:-1]
    return " › ".join(names)


def planned_tranches(programme: Programme) -> int:
    return programme.seed_capital_tranches or 1


def planned_total(programme: Programme) -> Decimal | None:
    amount = programme.seed_capital_tranche_amount
    return None if amount is None else amount * planned_tranches(programme)


@dataclass(frozen=True)
class Card:
    """One business in the grid, with what the card shows already worked out."""

    business: Business
    icon: str
    bars: list[bool]
    days_since_visit: int | None
    late: bool


def card_for(business: Business, programme: Programme, today: date) -> Card:
    count = getattr(business, "tranche_count", 0)
    planned = max(planned_tranches(programme), count, 1)
    last = getattr(business, "last_visit", None)
    days = (today - last).days if last else None
    return Card(
        business=business,
        icon=business.type if business.type in TYPE_ICONS else "other",
        bars=[i < count for i in range(planned)],
        days_since_visit=days,
        late=days is not None and days > LATE_AFTER_DAYS,
    )


# --- businesses list (board 07, M08)


def _filtered(
    request: HttpRequest, businesses: QuerySet[Business]
) -> tuple[QuerySet[Business], dict[str, str]]:
    form = BusinessFilterForm(request.GET)
    chosen = {"q": "", "status": "", "type": ""}
    if form.is_valid():
        chosen = {k: form.cleaned_data[k] or "" for k in chosen}
    if chosen["q"]:
        q = chosen["q"].strip()
        businesses = businesses.filter(Q(name__icontains=q) | Q(code__icontains=q))
    if chosen["status"]:
        businesses = businesses.filter(status=chosen["status"])
    if chosen["type"]:
        businesses = businesses.filter(type=chosen["type"])
    return businesses, chosen


def _chip_url(base: str, chosen: dict[str, str], **change: str) -> str:
    params = {**chosen, **change}
    query = "&".join(f"{k}={v}" for k, v in params.items() if v)
    return f"{base}?{query}" if query else base


@login_required
@require_GET
def business_list(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="businesses")
    scoped = businesses_for_user(request.user, acc.programme)
    counts = business_status_counts(scoped)
    businesses, chosen = _filtered(request, scoped)
    page = paginate(
        request, with_business_facts(businesses).order_by("name", "code"), LIST_PAGE_SIZE
    )
    today = today_in(acc.programme)
    base = reverse("dashboard:businesses", args=[code])
    status_chips = [
        (label, _chip_url(base, chosen, status=value), chosen["status"] == value)
        for value, label in [
            ("", _("All")),
            (BusinessStatus.ACTIVE, _("Active")),
            (
                BusinessStatus.STRUGGLING,
                _("Struggling · %(n)d") % {"n": counts.get("struggling", 0)},
            ),
            (BusinessStatus.CLOSED, _("Closed")),
        ]
    ]
    type_chips = [
        (
            label,
            _chip_url(base, chosen, type="" if chosen["type"] == value else value),
            chosen["type"] == value,
        )
        for value, label in [
            ("retail", _("Retail")),
            ("livestock", _("Livestock")),
            ("agriculture", _("Agriculture")),
            ("services", _("Services")),
        ]
    ]
    next_url = _chip_url(base, chosen, page=str(page.next_page_number())) if page.has_next() else ""
    context = {
        "page_title": _("Businesses"),
        "page": page,
        "cards": [card_for(b, acc.programme, today) for b in page],
        "active_count": counts.get(BusinessStatus.ACTIVE, 0),
        "status_chips": status_chips,
        "type_chips": type_chips,
        "chosen": chosen,
        "next_url": next_url,
        "planned_total": planned_total(acc.programme),
        "late_after": LATE_AFTER_DAYS,
    }
    if is_htmx(request) and request.GET.get("page"):
        return render_page(
            request,
            acc,
            "dashboard/livelihoods/_business_cards.html",
            context,
            partial="dashboard/livelihoods/_business_cards.html",
        )
    return render_page(request, acc, "dashboard/livelihoods/business_list.html", context)


# --- business detail (board 08, M09)


def _business_or_404(request: HttpRequest, acc: Access, pk: UUID) -> Business:
    business = (
        with_business_facts(businesses_for_user(request.user, acc.programme)).filter(pk=pk).first()
    )
    if business is None:
        raise Http404
    return business


def _can_add_tranche(acc: Access, business: Business) -> bool:
    if not acc.links["disburse"] or business.status == BusinessStatus.CLOSED:
        return False
    if acc.programme.seed_capital_tranche_amount is None:
        return True
    return getattr(business, "tranche_count", 0) < planned_tranches(acc.programme)


def _disbursements_context(
    request: HttpRequest,
    acc: Access,
    business: Business,
    *,
    form: TrancheForm | None = None,
    show_form: bool = False,
    saved: int | None = None,
    error_tranche: int | None = None,
) -> dict[str, Any]:
    disbursements = list(
        disbursements_for_user(request.user, acc.programme)
        .filter(business=business)
        .order_by("tranche_number")
    )
    next_tranche = (disbursements[-1].tranche_number + 1) if disbursements else 1
    if form is None:
        form = TrancheForm(
            initial={
                "amount": acc.programme.seed_capital_tranche_amount,
                "disbursed_on": today_in(acc.programme),
            }
        )
    complete = acc.programme.seed_capital_tranche_amount is not None and len(
        disbursements
    ) >= planned_tranches(acc.programme)
    return {
        "business": business,
        "disbursements": [
            (d, short_name(d.recorded_by.full_name, d.recorded_by.email)) for d in disbursements
        ],
        "next_tranche": next_tranche,
        "tranche_form": form,
        "show_tranche_form": show_form,
        "can_add_tranche": _can_add_tranche(acc, business) and not show_form,
        "saved_tranche": saved,
        "all_recorded": complete,
        "error_tranche": error_tranche,
    }


def _owner_rows(business: Business) -> list[Any]:
    return list(
        business.owners.select_related("cohort", "household", "household__area").order_by("code")
    )


@login_required
@require_GET
def business_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="businesses")
    business = _business_or_404(request, acc, pk)
    show_form = request.GET.get("form") == "tranche" and _can_add_tranche(acc, business)
    saved = request.GET.get("saved")
    disb = _disbursements_context(
        request,
        acc,
        business,
        show_form=show_form,
        saved=int(saved) if saved and saved.isdigit() else None,
    )
    if is_htmx(request) and "form" in request.GET:
        return render_page(
            request,
            acc,
            "dashboard/livelihoods/_disbursements.html",
            disb,
            partial="dashboard/livelihoods/_disbursements.html",
        )
    return _render_detail(request, acc, business, disb)


def _render_detail(
    request: HttpRequest, acc: Access, business: Business, disb: dict[str, Any]
) -> HttpResponse:
    owners = _owner_rows(business)
    first_area = owners[0].household.area if owners else None
    group_membership = (
        SavingsGroupMembership.objects.filter(participant__in=owners, left_on__isnull=True)
        .select_related("group")
        .order_by("joined_on")
        .first()
    )
    visits = [
        {
            "visit": v,
            "mentor": short_name(v.mentor.full_name, v.mentor.email),
            "checks": [
                (CHECKLIST_LABELS.get(key, key.replace("_", " ").capitalize()), bool(answer))
                for key, answer in (v.checklist or {}).items()
            ],
        }
        for v in mentor_visits_for_user(request.user, acc.programme)
        .filter(business=business)
        .order_by("-visited_on")
    ]
    context = {
        "page_title": business.name,
        "planned": planned_tranches(acc.programme),
        "area_path": area_path(first_area, skip_lowest=True),
        "owners": owners,
        "group_membership": group_membership,
        "visits": visits,
        "status_form": StatusForm(initial={"status": business.status}),
        **disb,
    }
    return render_page(request, acc, "dashboard/livelihoods/business_detail.html", context)


@login_required
@require_POST
def record_tranche(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.RECORD_DISBURSEMENT, active="businesses")
    business = _business_or_404(request, acc, pk)
    form = TrancheForm(request.POST)
    if form.is_valid():
        try:
            tranche = record_disbursement(
                business=business,
                amount=form.cleaned_data["amount"],
                disbursed_on=form.cleaned_data["disbursed_on"],
                recorded_by=acc.membership.user,
            )
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
        else:
            if not is_htmx(request):
                url = reverse("dashboard:business", args=[code, business.pk])
                return redirect(f"{url}?saved={tranche.tranche_number}#disbursements")
            business = _business_or_404(request, acc, pk)
            disb = _disbursements_context(request, acc, business, saved=tranche.tranche_number)
            return render_page(
                request,
                acc,
                "dashboard/livelihoods/_disbursements.html",
                disb,
                partial="dashboard/livelihoods/_disbursements.html",
            )
    disb = _disbursements_context(request, acc, business, form=form, show_form=True)
    disb["error_tranche"] = disb["next_tranche"]
    if is_htmx(request):
        return render_page(
            request,
            acc,
            "dashboard/livelihoods/_disbursements.html",
            disb,
            partial="dashboard/livelihoods/_disbursements.html",
        )
    # Without JavaScript, show the whole page again with the form open and its errors.
    return _render_detail(request, acc, business, disb)


@login_required
@require_POST
def change_status(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.RECORD_DISBURSEMENT, active="businesses")
    business = _business_or_404(request, acc, pk)
    form = StatusForm(request.POST)
    if form.is_valid():
        set_business_status(business, BusinessStatus(form.cleaned_data["status"]))
        messages.success(
            request, _("Status changed to %(s)s.") % {"s": BusinessStatus(business.status).label}
        )
    else:
        messages.error(request, _("Choose a status."))
    return redirect("dashboard:business", code=code, pk=business.pk)


# --- savings groups (board 09, M10)


@login_required
@require_GET
def savings_groups(request: HttpRequest, code: str) -> HttpResponse:
    """There is no list board: go to the chosen group (Switch group), else the first in scope."""
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="savings")
    groups = savings_groups_for_user(request.user, acc.programme).order_by("name")
    group: SavingsGroup | None = None
    chosen = request.GET.get("group", "")
    if chosen:
        try:
            group = groups.filter(pk=UUID(chosen)).first()
        except ValueError:
            group = None
    group = group or groups.first()
    if group is None:
        return render_page(
            request,
            acc,
            "dashboard/livelihoods/savings_group_empty.html",
            {"page_title": _("Savings groups")},
        )
    return redirect("dashboard:savings-group", code=code, pk=group.pk)


@login_required
@require_GET
def savings_group_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="savings")
    groups = savings_groups_for_user(request.user, acc.programme).order_by("name")
    group = groups.select_related("area__parent__parent__parent__parent").filter(pk=pk).first()
    if group is None:
        raise Http404
    ledger = group_ledger(group, year=today_in(acc.programme).year)
    show_all = request.GET.get("members") == "all"
    entries = (
        SavingsEntry.objects.filter(group=group)
        .select_related("member")
        .order_by("-entry_date", "-created_at")[:5]
    )
    context = {
        "page_title": group.name,
        "group": group,
        "groups": [{"pk": pk, "name": name} for pk, name in groups.values_list("pk", "name")],
        "group_count": groups.count(),
        "area_path": area_path(group.area),
        "ledger": ledger,
        "members": ledger.members if show_all else ledger.members[:5],
        "member_total": len(ledger.members),
        "show_all": show_all,
        "entries": entries,
        "cash_share": 100 - ledger.loan_share,
    }
    return render_page(request, acc, "dashboard/livelihoods/savings_group.html", context)
