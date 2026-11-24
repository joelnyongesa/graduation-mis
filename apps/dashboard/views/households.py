"""Households list and detail, reveal, surveys, consent and exit (wireframes 04, 05, M05, M06).

The list filters are sent by POST so a name typed into the search box never lands in a URL or a
server log (SPEC.md §8.4); codes, cohort and area could go in a GET, but one form keeps it simple.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID

from auditlog.models import LogEntry
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.models import AdminArea, ProgrammeMembership, Role
from apps.core.permissions import Capability
from apps.core.selectors import areas_for_user
from apps.monitoring.graduation import CriterionResult
from apps.monitoring.models import GraduationRecord, Metric, Operator, SurveyRound
from apps.monitoring.selectors import graduation_result_for_user
from apps.monitoring.services import record_outcome_survey
from apps.participants.models import (
    Cohort,
    ConsentRecord,
    Household,
    Participant,
    ParticipantStatus,
)
from apps.participants.selectors import (
    area_path,
    eligibility_lines,
    get_participant_for_user,
    household_businesses,
    household_memberships,
    household_rows_for_user,
    households_for_user,
    latest_survey,
    masked_identity_for_user,
    max_eligibility_score,
    participants_for_user,
    survey_timeline,
)
from apps.participants.services import (
    ANONYMISED,
    IdentityField,
    anonymise_participant,
    reveal_identity,
)
from apps.participants.services import withdraw_consent as withdraw_consent_service

from ..access import Access, access, short_name
from ..forms_households import (
    STATUS_CHIPS,
    ConfirmForm,
    ExitForm,
    HouseholdFilterForm,
    RevealForm,
    SurveyForm,
)
from .common import render_page

C = Capability
LIST_SIZE = 25

STATUS_BADGES = {
    ParticipantStatus.ACTIVE: "b-green",
    ParticipantStatus.ENROLLED: "b-blue",
    ParticipantStatus.GRADUATED: "b-gray",
    ParticipantStatus.EXITED: "b-red",
}

CRITERION_LABELS: dict[Metric, Any] = {
    Metric.MONTHLY_INCOME: _("Monthly income"),
    Metric.MONTHLY_SAVINGS: _("Monthly savings"),
    Metric.ASSET_VALUE: _("Asset value"),
    Metric.FOOD_SECURE: _("Food secure"),
    Metric.CHILDREN_IN_SCHOOL: _("Children in school"),
    Metric.HAS_ACTIVE_BUSINESS: _("Has active business"),
    Metric.IS_SAVINGS_GROUP_MEMBER: _("Savings group member"),
}
OPERATOR_SYMBOLS = {Operator.GTE: "≥", Operator.LTE: "≤", Operator.EQ: "="}


def _display_name(participant: Participant | None, household: Household) -> str:
    if participant is None:
        return household.code
    if participant.anonymised_at is not None:
        return ANONYMISED
    return f"{participant.first_name} {participant.last_name}"


def _money(value: Decimal) -> str:
    return f"{value:,.0f}" if value == value.to_integral() else f"{value:,.2f}"


def criterion_line(result: CriterionResult) -> dict[str, Any]:
    """'Monthly income ≥ 6,000' with the observed value, as on board 05."""
    label = str(CRITERION_LABELS[result.metric])
    if result.operator in OPERATOR_SYMBOLS and result.threshold is not None:
        label = f"{label} {OPERATOR_SYMBOLS[result.operator]} {_money(result.threshold)}"
    observed = result.observed
    if isinstance(observed, bool):
        shown = str(_("Yes")) if observed else str(_("No"))
    elif isinstance(observed, Decimal):
        shown = _money(observed)
    else:
        shown = "—"
    return {"label": label, "shown": shown, "passed": result.passed, "status": result.status}


# --- list


def _area_choices(request: HttpRequest, acc: Access) -> QuerySet[AdminArea]:
    """The highest level of the user's areas: whole programme for most, own areas for mentors."""
    areas = areas_for_user(request.user, acc.programme).select_related("programme")
    top = areas.order_by("level").values_list("level", flat=True).first()
    return areas.filter(level=top).order_by("name") if top is not None else areas


def _row(household: Household) -> dict[str, Any]:
    participants = list(household.participants.all())
    primary = participants[0] if participants else None
    survey = latest_survey(household)
    status = ParticipantStatus(primary.status) if primary else None
    return {
        "household": household,
        "name": _display_name(primary, household),
        "anonymised": bool(primary and primary.anonymised_at),
        "cohort": primary.cohort.name if primary else "—",
        "status": status.label if status else "—",
        "badge": STATUS_BADGES.get(status, "b-gray") if status else "b-gray",
        "survey": survey,
        "survey_label": SurveyRound(survey.round).label if survey else "",
    }


@login_required
@require_http_methods(["GET", "POST"])
def household_list(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="households")
    data = request.POST if request.method == "POST" else request.GET
    level_names = acc.programme.admin_level_names
    areas = _area_choices(request, acc)
    top_level = areas.values_list("level", flat=True).first()
    area_label = level_names[top_level] if top_level is not None else level_names[0]
    form = HouseholdFilterForm(
        data or None,
        areas=areas,
        cohorts=Cohort.objects.filter(programme=acc.programme).order_by("start_date"),
        area_label=area_label + "s",
    )
    filters: dict[str, Any] = {}
    if form.is_valid():
        filters = {
            "query": (form.cleaned_data["q"] or "").strip(),
            "cohort_id": form.cleaned_data["cohort"].pk if form.cleaned_data["cohort"] else None,
            "area": form.cleaned_data["area"],
            "status": form.cleaned_data["status"],
        }
    rows_qs = household_rows_for_user(request.user, acc.programme, **filters)
    page = Paginator(rows_qs, LIST_SIZE).get_page(data.get("page"))
    status_value = filters.get("status", "")
    context = {
        "page_title": _("Households"),
        "form": form,
        "page": page,
        "rows": [_row(h) for h in page.object_list],
        "chips": [
            {"value": value, "label": label, "on": value == status_value}
            for value, label in STATUS_CHIPS
        ],
        "household_total": households_for_user(request.user, acc.programme).count(),
    }
    return render_page(
        request,
        acc,
        "dashboard/households/list.html",
        context,
        partial="dashboard/households/_results.html",
    )


# --- detail


def _household_for(request: HttpRequest, acc: Access, pk: UUID) -> Household:
    household = (
        households_for_user(request.user, acc.programme)
        .filter(pk=pk)
        .select_related("area__parent__parent__parent__parent__parent")
        .prefetch_related("outcome_surveys")
        .first()
    )
    if household is None:
        raise Http404
    return household


def _detail_context(
    request: HttpRequest, acc: Access, household: Household, revealed: dict[str, Any] | None
) -> dict[str, Any]:
    people = list(
        participants_for_user(request.user, acc.programme)
        .filter(household=household)
        .order_by("created_at")
    )
    primary = people[0] if people else None
    consent = None
    consent_by_role = ""
    if primary is not None:
        consent = (
            ConsentRecord.objects.filter(participant=primary)
            .select_related("obtained_by")
            .order_by("-obtained_at")
            .first()
        )
        if consent is not None:
            role = (
                ProgrammeMembership.objects.filter(
                    user=consent.obtained_by, programme=acc.programme
                )
                .values_list("role", flat=True)
                .first()
            )
            consent_by_role = str(Role(role).label) if role else ""
    result = graduation_result_for_user(request.user, acc.programme, household.pk)
    lines = [criterion_line(c) for c in result.criteria] if result else []
    met = sum(1 for line in lines if line["passed"])
    status = ParticipantStatus(primary.status) if primary else None
    businesses = list(household_businesses(household))
    return {
        "page_title": _display_name(primary, household),
        "household": household,
        "people": people,
        "primary": primary,
        "status_label": status.label if status else "",
        "status_badge": STATUS_BADGES.get(status, "b-gray") if status else "b-gray",
        "area_path": area_path(household.area),
        "identity": masked_identity_for_user(request.user, primary) if primary else None,
        "revealed": revealed,
        "reveal_form": RevealForm(),
        "consent": consent,
        "consent_by": short_name(consent.obtained_by.full_name, consent.obtained_by.email)
        if consent
        else "",
        "consent_by_role": consent_by_role,
        "timeline": survey_timeline(household, primary.cohort if primary else None),
        "result": result,
        "criteria": lines,
        "met": met,
        "met_pct": round(met * 100 / len(lines)) if lines else 0,
        "graduation": GraduationRecord.objects.filter(household=household).first(),
        "businesses": businesses,
        "tranches_planned": acc.programme.seed_capital_tranches,
        "memberships": list(household_memberships(household)),
        "eligibility": eligibility_lines(acc.programme, household.eligibility_answers),
        "max_score": max_eligibility_score(acc.programme),
        "can_exit": acc.links["enrol"] and primary is not None and primary.anonymised_at is None,
    }


@login_required
@require_http_methods(["GET"])
def household_detail(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="households")
    household = _household_for(request, acc, pk)
    return render_page(
        request,
        acc,
        "dashboard/households/detail.html",
        _detail_context(request, acc, household, None),
    )


@login_required
@require_POST
def reveal(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    """Reveal national ID and phone together; one audit entry per field, with the reason."""
    acc = access(request, code, C.REVEAL_IDENTITY, active="households")
    participant = get_participant_for_user(request.user, acc.programme, pk)
    if participant is None:
        raise Http404
    form = RevealForm(request.POST)
    if not form.is_valid():
        return HttpResponse(str(_("Choose a reason.")), status=400)
    user = acc.membership.user
    values: dict[str, str] = {}
    try:
        for field in IdentityField:
            values[field.value] = reveal_identity(
                user=user, participant=participant, field=field, reason=form.cleaned_data["reason"]
            )
    except ValidationError:
        values = {}
    entry = (
        LogEntry.objects.filter(
            action=LogEntry.Action.ACCESS, object_pk=str(participant.pk), actor=user
        )
        .order_by("-pk")
        .first()
    )
    revealed = {
        "national_id": values.get(IdentityField.NATIONAL_ID.value, ""),
        "phone_number": values.get(IdentityField.PHONE_NUMBER.value, ""),
        "entry": entry,
        "none": not values,
    }
    household = _household_for(request, acc, participant.household_id)
    response = render_page(
        request,
        acc,
        "dashboard/households/detail.html",
        _detail_context(request, acc, household, revealed),
        partial="dashboard/households/_identity.html",
    )
    response["Cache-Control"] = "no-store"
    return response


# --- surveys and consent


@login_required
@require_http_methods(["GET", "POST"])
def add_survey(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    """Enter an outcome survey on the web. Same roles as enrolment (data-entry staff)."""
    acc = access(request, code, C.ENROL_PARTICIPANT, active="households")
    household = _household_for(request, acc, pk)
    form = SurveyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        children = {"yes": True, "no": False}.get(data["children_in_school"])
        try:
            record_outcome_survey(
                household=household,
                round=SurveyRound(data["round"]),
                conducted_on=data["conducted_on"],
                monthly_income=data["monthly_income"],
                monthly_savings=data["monthly_savings"],
                asset_value=data["asset_value"],
                food_secure=data["food_secure"] == "yes",
                children_in_school=children,
            )
        except ValidationError as error:
            _apply_errors(form, error)
        else:
            messages.success(request, _("Survey saved."))
            return redirect(reverse("dashboard:household", args=[code, household.pk]) + "#survey")
    return render_page(
        request,
        acc,
        "dashboard/households/survey.html",
        {"page_title": _("Add survey"), "household": household, "form": form},
    )


def _apply_errors(form: Any, error: ValidationError) -> None:
    if hasattr(error, "error_dict"):
        for field, problems in error.message_dict.items():
            target = field if field in form.fields else None
            for problem in problems:
                form.add_error(target, problem)
    else:
        for problem in error.messages:
            form.add_error(None, problem)


@login_required
@require_http_methods(["GET"])
def consent_history(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.VIEW_PARTICIPANT_NAMES, active="households")
    household = _household_for(request, acc, pk)
    people = participants_for_user(request.user, acc.programme).filter(household=household)
    records = (
        ConsentRecord.objects.filter(participant__in=people)
        .select_related("participant", "obtained_by")
        .order_by("-obtained_at")
    )
    return render_page(
        request,
        acc,
        "dashboard/households/consent.html",
        {
            "page_title": _("Consent history"),
            "household": household,
            "records": [
                {
                    "record": r,
                    "by": short_name(r.obtained_by.full_name, r.obtained_by.email),
                }
                for r in records
            ],
            "can_withdraw": acc.links["enrol"],
        },
    )


# --- withdrawal and exit (SPEC.md §8.7, §8.8)


def _participant_for_change(request: HttpRequest, acc: Access, pk: UUID) -> Participant:
    participant = get_participant_for_user(request.user, acc.programme, pk)
    if participant is None or participant.anonymised_at is not None:
        raise Http404
    return participant


@login_required
@require_http_methods(["GET", "POST"])
def withdraw_consent(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.ENROL_PARTICIPANT, active="households")
    participant = _participant_for_change(request, acc, pk)
    form = ConfirmForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            withdraw_consent_service(participant, by=acc.membership.user)
        except ValidationError as error:
            _apply_errors(form, error)
        else:
            messages.success(request, _("Consent withdrawn. The participant has been anonymised."))
            return redirect("dashboard:household", code=code, pk=participant.household_id)
    return render_page(
        request,
        acc,
        "dashboard/households/confirm.html",
        {
            "page_title": _("Record consent withdrawal"),
            "participant": participant,
            "form": form,
            "action": "withdraw",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def exit_participant(request: HttpRequest, code: str, pk: UUID) -> HttpResponse:
    acc = access(request, code, C.ENROL_PARTICIPANT, active="households")
    participant = _participant_for_change(request, acc, pk)
    form = ExitForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            anonymise_participant(participant, form.cleaned_data["reason"], by=acc.membership.user)
        except ValidationError as error:
            _apply_errors(form, error)
        else:
            messages.success(request, _("Participant exited and anonymised."))
            return redirect("dashboard:household", code=code, pk=participant.household_id)
    return render_page(
        request,
        acc,
        "dashboard/households/confirm.html",
        {
            "page_title": _("Exit and anonymise"),
            "participant": participant,
            "form": form,
            "action": "exit",
        },
    )
