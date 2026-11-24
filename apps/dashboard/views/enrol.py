"""Enrol participant: a five-step form in one page (wireframes 06, M07).

With JavaScript one step shows at a time; without it every step shows and the form still submits.
The location selects narrow through HTMX (`area_options`), and the eligibility score is computed on
the server (`score`), never in the browser. Saving runs register_household and enrol_participant in
one transaction, so a failure leaves nothing behind.
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpRequest, HttpResponse, QueryDict
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import require_GET, require_http_methods

from apps.core.models import AdminArea, Programme
from apps.core.permissions import Capability
from apps.participants.selectors import max_eligibility_score
from apps.participants.services import (
    ConsentInput,
    IdentityInput,
    PersonInput,
    compute_eligibility_score,
    enrol_participant,
    register_household,
)

from ..access import access, short_name
from ..forms_households import EnrolForm
from .common import render_page

STEPS = [_("Consent"), _("Household"), _("Eligibility"), _("Participant"), _("Review")]

# Model and service field names → the wizard's field names, for error messages.
ERROR_FIELDS = {
    "size": "household_size",
    "obtained_at": "obtained_on",
    "consent_version": "consent_version",
    "method": "method",
    "first_name": "first_name",
    "last_name": "last_name",
    "sex": "sex",
    "year_of_birth": "year_of_birth",
    "cohort": "cohort",
    "national_id": "national_id",
    "phone_number": "phone_number",
}


def location_levels(programme: Programme, data: QueryDict | dict[str, Any]) -> list[dict[str, Any]]:
    """One select per admin level. A level lists the children of the area chosen above it; the
    top level lists every top-level area. A choice that no longer fits its parent is dropped."""
    levels = []
    parent: AdminArea | None = None
    for level, name in enumerate(programme.admin_level_names):
        key = f"area_{level}"
        if level == 0:
            options = AdminArea.objects.filter(programme=programme, level=0)
        elif parent is not None:
            options = AdminArea.objects.filter(programme=programme, parent=parent)
        else:
            options = AdminArea.objects.none()
        options_list = list(options.order_by("name"))
        chosen = str(data.get(key, "") or "")
        selected = next((a for a in options_list if str(a.pk) == chosen), None)
        levels.append({"key": key, "label": name, "options": options_list, "selected": selected})
        parent = selected
    return levels


def score_context(programme: Programme, data: QueryDict | dict[str, Any]) -> dict[str, Any]:
    """The eligibility score for the answers in `data`, or why it cannot be shown yet."""
    questions = programme.eligibility_questions.get("questions", [])
    answers: dict[str, Any] = {}
    for q in questions:
        value = str(data.get(f"q_{q['key']}", "") or "")
        if q["type"] == "boolean":
            if value not in {"yes", "no"}:
                break
            answers[q["key"]] = value == "yes"
        else:
            if value not in {o["value"] for o in q["options"]}:
                break
            answers[q["key"]] = value
    maximum = max_eligibility_score(programme)
    threshold = programme.eligibility_threshold
    if len(answers) != len(questions) or not questions:
        return {"complete": False, "maximum": maximum, "threshold": threshold}
    score = compute_eligibility_score(programme.eligibility_questions, answers)
    return {
        "complete": True,
        "score": score,
        "maximum": maximum,
        "threshold": threshold,
        "eligible": threshold is None or score >= threshold,
        "pct": round(score * 100 / maximum) if maximum else 0,
    }


def _obtained_at(programme: Programme, day: Any) -> datetime:
    """Now if consent was obtained today; otherwise midday of that day, programme time."""
    tz = ZoneInfo(programme.timezone)
    if day == timezone.localdate(timezone=tz):
        return timezone.now()
    return datetime.combine(day, time(12, 0), tzinfo=tz)


def _apply(form: EnrolForm, error: ValidationError) -> None:
    if not hasattr(error, "error_dict"):
        for message in error.messages:
            form.add_error(None, message)
        return
    for field, problems in error.message_dict.items():
        target = ERROR_FIELDS.get(field)
        if field == "area":
            target = form.level_fields[-1] if form.level_fields else None
        for problem in problems:
            form.add_error(target if target in form.fields else None, problem)


@login_required
@require_http_methods(["GET", "POST"])
def enrol(request: HttpRequest, code: str) -> HttpResponse:
    acc = access(request, code, Capability.ENROL_PARTICIPANT, active="households")
    programme = acc.programme
    posted = request.method == "POST"
    refresh = posted and "_refresh" in request.POST  # no-JS: update the location choices
    form = EnrolForm(request.POST if posted else None, programme=programme)
    if posted and not refresh and form.is_valid():
        data = form.cleaned_data
        user = acc.membership.user
        identity = None
        if data["national_id"] or data["phone_number"]:
            identity = IdentityInput(
                national_id=data["national_id"], phone_number=data["phone_number"]
            )
        try:
            with transaction.atomic():
                household = register_household(
                    programme=programme,
                    area=form.area,  # type: ignore[arg-type]  # set when the form is valid
                    size=data["household_size"],
                    eligibility_answers=form.answers(),
                )
                enrol_participant(
                    household=household,
                    cohort=data["cohort"],
                    person=PersonInput(
                        first_name=data["first_name"].strip(),
                        last_name=data["last_name"].strip(),
                        sex=data["sex"],
                        year_of_birth=data["year_of_birth"],
                    ),
                    identity=identity,
                    consent=ConsentInput(
                        consent_version=data["consent_version"].strip(),
                        obtained_at=_obtained_at(programme, data["obtained_on"]),
                        obtained_by=user,
                        method=data["method"],
                    ),
                )
        except ValidationError as error:
            _apply(form, error)
        else:
            messages.success(
                request,
                _("Participant enrolled. Household %(code)s was created.")
                % {"code": household.code},
            )
            return redirect("dashboard:household", code=code, pk=household.pk)
    data_source = request.POST if posted else {}
    user = acc.membership.user
    first_error_step = _first_error_step(form) if posted and not refresh else 0
    levels = location_levels(programme, data_source)
    if posted and not refresh:
        for level in levels:
            level["errors"] = form[level["key"]].errors
    context = {
        "page_title": _("Enrol participant"),
        "form": form,
        "steps": STEPS,
        "levels": levels,
        "questions": [form[name] for name in form.question_fields],
        "score": score_context(programme, data_source),
        "recorder": short_name(user.full_name, user.email),
        "code_example": f"{programme.code_prefix}-{timezone.localdate().year}-000301",
        "start_step": first_error_step,
    }
    return render_page(request, acc, "dashboard/enrol/enrol.html", context)


def _first_error_step(form: EnrolForm) -> int:
    """Open the wizard on the first step that has an error."""
    steps = [
        {"consent_version", "obtained_on", "method", "consent_given"},
        {"household_size", "cohort", *form.level_fields},
        set(form.question_fields),
        {"first_name", "last_name", "sex", "year_of_birth", "national_id", "phone_number"},
    ]
    for index, names in enumerate(steps):
        if names & set(form.errors):
            return index
    return 4 if form.errors else 0


@login_required
@require_GET
def area_options(request: HttpRequest, code: str) -> HttpResponse:
    """The location selects for the areas chosen so far (HTMX)."""
    acc = access(request, code, Capability.ENROL_PARTICIPANT, active="households")
    return render(
        request,
        "dashboard/enrol/_location.html",
        {"levels": location_levels(acc.programme, request.GET), "programme": acc.programme},
    )


@login_required
@require_GET
def score(request: HttpRequest, code: str) -> HttpResponse:
    """The eligibility score for the answers so far, computed on the server (HTMX)."""
    acc = access(request, code, Capability.ENROL_PARTICIPANT, active="households")
    return render(
        request,
        "dashboard/enrol/_score.html",
        {"score": score_context(acc.programme, request.GET), "programme": acc.programme},
    )
