"""Dashboard views (SPEC.md §12, ADR 0015). Server-rendered; HTMX swaps list tables in place.

Every view: `login_required`, then `access()` with one capability, then scoped selectors. Lists
render only their table when HTMX asks (`request.htmx`), the full page otherwise, so every page
works without JavaScript.
"""

from __future__ import annotations

import csv
from typing import Any
from uuid import UUID

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Page, Paginator
from django.db.models import Count, DecimalField, OuterRef, Q, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.core.demo import DEMO_USERS
from apps.core.models import AdminArea, Role
from apps.core.permissions import Capability
from apps.core.selectors import area_subtree_q, areas_for_user
from apps.integrations.kobo.models import SubmissionStatus
from apps.integrations.kobo.selectors import submissions_for_user
from apps.integrations.kobo.services import reprocess_submission
from apps.livelihoods.models import SavingsEntry, SavingsEntryType, SavingsGroupMembership
from apps.livelihoods.selectors import (
    businesses_for_user,
    disbursements_for_user,
    savings_groups_for_user,
)
from apps.monitoring.models import GraduationRecord
from apps.monitoring.selectors import (
    graduation_result_for_user,
    mentor_visits_for_user,
    outcome_surveys_for_user,
)
from apps.monitoring.services import record_mentor_visit
from apps.participants.models import Cohort, ParticipantStatus
from apps.participants.selectors import (
    Breakdown,
    get_participant_for_user,
    households_for_user,
    masked_identity_for_user,
    participant_counts_for_user,
    participants_for_user,
)
from apps.participants.services import IdentityField, reveal_identity

from .access import Access, access
from .context_processors import THEME_COOKIE, THEMES
from .forms import (
    BusinessFilterForm,
    HouseholdFilterForm,
    MentorVisitForm,
    SubmissionFilterForm,
)
from .selectors import dashboard_programmes_for_user, overview_for_user

PAGE_SIZE = 25
C = Capability


def _page(request: HttpRequest, queryset: QuerySet[Any]) -> Page[Any]:
    return Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))


def _list(request: HttpRequest, template: str, table: str, context: dict[str, Any]) -> HttpResponse:
    """The table alone for an HTMX request; the whole page otherwise."""
    if getattr(request, "htmx", False):
        return render(request, table, context)
    return render(request, template, context)


def _context(acc: Access, **extra: Any) -> dict[str, Any]:
    return {"programme": acc.programme, "links": acc.links, "role": acc.membership.role, **extra}


# --- sign-in, programme switcher, theme


class LoginView(auth_views.LoginView):
    """Django's login view, plus one-tap demo buttons when DEMO_MODE is on (ADR 0007)."""

    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if settings.DEMO_MODE and settings.DEMO_USER_PASSWORD:
            context["demo_accounts"] = [
                (email, Role(role).label) for email, role in DEMO_USERS.items()
            ]
            context["demo_password"] = settings.DEMO_USER_PASSWORD
        return context


@login_required
@require_GET
def home(request: HttpRequest) -> HttpResponse:
    """Programme switcher; goes straight to the overview when there is only one."""
    programmes = dashboard_programmes_for_user(request.user)
    if len(programmes) == 1:
        return redirect("dashboard:overview", code=programmes[0].code)
    return render(request, "dashboard/home.html", {"programmes": programmes})


@require_POST
def set_theme(request: HttpRequest) -> HttpResponse:
    """Remember light, dark or automatic (the browser's setting) in a cookie."""
    theme = request.POST.get("theme", "auto")
    target = request.POST.get("next", "/")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        target = "/"
    response = redirect(target)
    if theme in THEMES:
        response.set_cookie(
            THEME_COOKIE,
            theme,
            max_age=60 * 60 * 24 * 365,
            samesite="Lax",
            secure=request.is_secure(),
        )
    return response


# --- overview and charts


@login_required
@require_GET
def overview(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_DASHBOARD)
    return render(
        request,
        "dashboard/overview.html",
        _context(acc, overview=overview_for_user(request.user, acc.programme)),
    )


@login_required
@require_GET
def chart_graduation(request: HttpRequest, code: str) -> JsonResponse:
    """Graduation rate per cohort; null where the rate is suppressed."""
    acc = access(request, code, C.VIEW_DASHBOARD)
    rows = overview_for_user(request.user, acc.programme).cohorts
    return JsonResponse(
        {
            "labels": [row.cohort for row in rows],
            "values": [None if row.rate is None else float(row.rate) for row in rows],
        }
    )


@login_required
@require_GET
def chart_status(request: HttpRequest, code: str) -> JsonResponse:
    """Participants by status; null where the count is suppressed."""
    acc = access(request, code, C.VIEW_DASHBOARD)
    table = participant_counts_for_user(request.user, acc.programme, by=Breakdown.STATUS)
    return JsonResponse(
        {
            "labels": [str(ParticipantStatus(cell.label).label) for cell in table.rows],
            "values": [cell.value for cell in table.rows],
        }
    )


# --- households


def _area_choices(acc: Access, request: HttpRequest) -> QuerySet[AdminArea]:
    """The highest level of the user's areas: whole programme for most, own areas for mentors."""
    areas = areas_for_user(request.user, acc.programme).select_related("programme")
    top = areas.order_by("level").values_list("level", flat=True).first()
    return areas.filter(level=top).order_by("name") if top is not None else areas


@login_required
@require_GET
def households(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    form = HouseholdFilterForm(
        request.GET or None,
        areas=_area_choices(acc, request),
        cohorts=Cohort.objects.filter(programme=acc.programme)
        .select_related("programme")
        .order_by("start_date"),
    )
    rows = households_for_user(request.user, acc.programme).prefetch_related("participants")
    if form.is_valid():
        data = form.cleaned_data
        if data["q"]:
            rows = rows.filter(code__icontains=data["q"].strip())
        if data["area"]:
            rows = rows.filter(area_subtree_q([data["area"]], field="area"))
        if data["cohort"]:
            rows = rows.filter(participants__cohort=data["cohort"]).distinct()
    page = _page(request, rows.order_by("code"))
    return _list(
        request,
        "dashboard/households.html",
        "dashboard/_households_table.html",
        _context(acc, form=form, page=page),
    )


@login_required
@require_GET
def household_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    household = households_for_user(request.user, acc.programme).filter(pk=pk).first()
    if household is None:
        raise Http404
    members = participants_for_user(request.user, acc.programme).filter(household=household)
    people = [(p, masked_identity_for_user(request.user, p)) for p in members]
    return render(
        request,
        "dashboard/household_detail.html",
        _context(
            acc,
            household=household,
            people=people,
            surveys=outcome_surveys_for_user(request.user, acc.programme)
            .filter(household=household)
            .order_by("conducted_on"),
            result=graduation_result_for_user(request.user, acc.programme, household.pk),
            graduation=GraduationRecord.objects.filter(household=household).first(),
        ),
    )


@login_required
@require_POST
def reveal(request: HttpRequest, code: str, pk: UUID, field: str) -> HttpResponse:
    """Show one full identity value; audit-logged by the service (§7, ADR 0010)."""
    acc = access(request, code, C.REVEAL_IDENTITY)
    participant = get_participant_for_user(request.user, acc.programme, pk)
    if participant is None or field not in IdentityField.values:
        raise Http404
    identity_field = IdentityField(field)
    value = reveal_identity(user=acc.membership.user, participant=participant, field=identity_field)
    response = _list(
        request,
        "dashboard/revealed.html",
        "dashboard/_revealed.html",
        _context(
            acc,
            value=value,
            field_label=identity_field.label,
            household_id=participant.household_id,
        ),
    )
    response["Cache-Control"] = "no-store"
    return response


# --- businesses


@login_required
@require_GET
def businesses(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    form = BusinessFilterForm(request.GET or None)
    rows = businesses_for_user(request.user, acc.programme)
    if form.is_valid():
        if form.cleaned_data["q"]:
            rows = rows.filter(code__icontains=form.cleaned_data["q"].strip())
        if form.cleaned_data["status"]:
            rows = rows.filter(status=form.cleaned_data["status"])
    page = _page(request, rows.order_by("code"))
    return _list(
        request,
        "dashboard/businesses.html",
        "dashboard/_businesses_table.html",
        _context(acc, form=form, page=page),
    )


@login_required
@require_GET
def business_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    business = businesses_for_user(request.user, acc.programme).filter(pk=pk).first()
    if business is None:
        raise Http404
    return render(
        request,
        "dashboard/business_detail.html",
        _context(
            acc,
            business=business,
            disbursements=disbursements_for_user(request.user, acc.programme)
            .filter(business=business)
            .order_by("tranche_number"),
            visits=mentor_visits_for_user(request.user, acc.programme)
            .filter(business=business)
            .order_by("-visited_on"),
        ),
    )


@login_required
@require_http_methods(["GET", "POST"])
def record_visit(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    """The mentor visit form: Field Mentors only, for businesses in their areas (§7)."""
    acc = access(request, code, C.RECORD_MENTOR_VISIT)
    business = businesses_for_user(request.user, acc.programme).filter(pk=pk).first()
    if business is None:
        raise Http404
    form = MentorVisitForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            record_mentor_visit(
                business=business,
                mentor=acc.membership.user,
                visited_on=form.cleaned_data["visited_on"],
                checklist=form.checklist(),
                notes=form.cleaned_data["notes"],
            )
        except ValidationError as error:
            for message in error.messages:
                form.add_error(None, message)
        else:
            return redirect("dashboard:business", code=code, pk=business.pk)
    return render(
        request, "dashboard/mentor_visit_form.html", _context(acc, business=business, form=form)
    )


# --- savings groups


def _savings_total() -> Subquery:
    return Subquery(
        SavingsEntry.objects.filter(group=OuterRef("pk"), entry_type=SavingsEntryType.SAVING)
        .values("group")
        .annotate(total=Sum("amount"))
        .values("total"),
        output_field=DecimalField(max_digits=14, decimal_places=2),
    )


@login_required
@require_GET
def savings_groups(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    rows = savings_groups_for_user(request.user, acc.programme).annotate(
        member_count=Count("memberships", filter=Q(memberships__left_on__isnull=True)),
        savings=_savings_total(),
    )
    page = _page(request, rows.order_by("code"))
    return _list(
        request,
        "dashboard/savings_groups.html",
        "dashboard/_savings_groups_table.html",
        _context(acc, page=page),
    )


@login_required
@require_GET
def savings_group_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES)
    group = savings_groups_for_user(request.user, acc.programme).filter(pk=pk).first()
    if group is None:
        raise Http404
    totals = {
        row["entry_type"]: row["total"]
        for row in SavingsEntry.objects.filter(group=group)
        .values("entry_type")
        .annotate(total=Coalesce(Sum("amount"), 0, output_field=DecimalField()))
    }
    members = (
        SavingsGroupMembership.objects.filter(group=group)
        .select_related("participant")
        .order_by("left_on", "participant__code")
    )
    return render(
        request,
        "dashboard/savings_group_detail.html",
        _context(
            acc,
            group=group,
            members=members,
            totals=[(t.label, totals.get(t.value)) for t in SavingsEntryType],
        ),
    )


# --- support and exports


@login_required
@require_http_methods(["GET", "POST"])
def submissions(request: HttpRequest, code: str) -> HttpResponse:
    """Raw Kobo submissions for Programme Admins: status and failing fields, never values."""
    acc = access(request, code, C.EDIT_PROGRAMME_CONFIG)
    rows = submissions_for_user(request.user, acc.programme)
    if request.method == "POST":
        try:
            submission_id = UUID(request.POST.get("submission", ""))
        except ValueError:
            raise Http404 from None
        submission = rows.filter(pk=submission_id).first()
        if submission is None or submission.status == SubmissionStatus.PROCESSED:
            raise Http404
        reprocess_submission(submission)
        return redirect(f"{request.path}?{request.GET.urlencode()}")
    form = SubmissionFilterForm(request.GET or None)
    if form.is_valid() and form.cleaned_data["status"]:
        rows = rows.filter(status=form.cleaned_data["status"])
    page = _page(request, rows.defer("payload"))
    return _list(
        request,
        "dashboard/submissions.html",
        "dashboard/_submissions_table.html",
        _context(acc, form=form, page=page),
    )


@login_required
@require_GET
def export_households(request: HttpRequest, code: str) -> HttpResponse:
    """Households as CSV for Programme Admins and M&E Officers. Codes only: no names or IDs."""
    acc = access(request, code, C.EXPORT_CSV)
    rows = (
        households_for_user(request.user, acc.programme)
        .annotate(
            participant_count=Count("participants"),
            graduated=Count(
                "participants", filter=Q(participants__status=ParticipantStatus.GRADUATED)
            ),
        )
        .order_by("code")
    )
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{acc.programme.code}-households.csv"'
    writer = csv.writer(response)
    writer.writerow(
        [
            "household_code",
            "area_code",
            "area_name",
            "size",
            "eligibility_score",
            "participants",
            "graduated",
        ]
    )
    for h in rows:
        writer.writerow(
            [
                h.code,
                h.area.code,
                h.area.name,
                h.size,
                h.eligibility_score,
                h.participant_count,
                h.graduated,
            ]
        )
    return response


@login_required
@require_GET
def export_aggregates(request: HttpRequest, code: str) -> HttpResponse:
    """Participants per top-level area as CSV; suppressed for Government Viewers (ADR 0011)."""
    acc = access(request, code, C.EXPORT_AGGREGATES)
    table = participant_counts_for_user(request.user, acc.programme, by=Breakdown.TOP_AREA)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="{acc.programme.code}-participants-by-area.csv"'
    )
    writer = csv.writer(response)
    level_name = acc.programme.admin_level_names[0]
    writer.writerow([level_name.lower(), "participants"])
    for cell in table.rows:
        writer.writerow([cell.label, "<5" if cell.suppressed else cell.value])
    writer.writerow([str(_("Total")), "<5" if table.total_suppressed else table.total])
    return response
