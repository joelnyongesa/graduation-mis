"""Turn a stored Kobo payload into records, through the normal services (ADR 0014).

Each processor reads the values named by the form's field map, converts them, looks up related
records by code within the programme, and calls a service. Problems are collected per field and
raised together as one ValidationError. Error messages never repeat the submitted value, so they
can be stored and shown without leaking personal data.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, cast
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db.models import Model
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, FieldErrors, Programme, User
from apps.livelihoods.models import Business
from apps.monitoring.models import CHECKLIST_ITEMS, SurveyRound, VisitSource
from apps.monitoring.services import record_mentor_visit, record_outcome_survey
from apps.participants.models import Cohort, Household
from apps.participants.services import (
    ConsentInput,
    IdentityInput,
    PersonInput,
    enrol_participant,
    register_household,
)

from .fields import CHECKLIST_PREFIX, ELIGIBILITY_PREFIX, Target
from .models import FormMapping

REQUIRED = _("This field is required.")


class Invalid(Exception):
    """A value that cannot be converted. The message must not contain the value."""


# --- converters: payload text → Python value


def to_text(value: Any) -> str:
    return str(value).strip()


def to_int(value: Any) -> int:
    try:
        return int(str(value).strip())
    except ValueError:
        raise Invalid(_("Enter a whole number.")) from None


def to_decimal(value: Any) -> Decimal:
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        raise Invalid(_("Enter a number.")) from None
    if not number.is_finite():
        raise Invalid(_("Enter a number."))
    return number


def to_date(value: Any) -> date:
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        raise Invalid(_("Enter a date as YYYY-MM-DD.")) from None


_TRUE = {"yes", "true", "1"}
_FALSE = {"no", "false", "0"}


def to_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise Invalid(_("Enter yes or no."))


def to_round(value: Any) -> SurveyRound:
    if str(value).strip() not in SurveyRound.values:
        raise Invalid(_("Enter baseline, midline or endline."))
    return SurveyRound(str(value).strip())


class PayloadReader:
    """Reads mapped values from one payload and collects every problem before failing."""

    def __init__(self, mapping: FormMapping, payload: dict[str, Any]) -> None:
        self.mapping = mapping
        self.programme: Programme = mapping.programme
        self.payload = payload
        self.errors: FieldErrors = {}

    def _raw(self, field: str) -> Any:
        key = self.mapping.field_map.get(field)
        value = self.payload.get(key) if key else None
        return None if value is None or value == "" else value

    def required[T](self, field: str, convert: Callable[[Any], T]) -> T:
        """The converted value. On a problem it records the error and returns a placeholder;
        callers must call `finish()`, which raises, before using any value."""
        value = self._raw(field)
        if value is None:
            self.errors[field] = [REQUIRED]
            return cast(T, None)
        return self._convert(field, value, convert)

    def optional[T](self, field: str, convert: Callable[[Any], T]) -> T | None:
        value = self._raw(field)
        return None if value is None else self._convert(field, value, convert)

    def _convert[T](self, field: str, value: Any, convert: Callable[[Any], T]) -> T:
        try:
            return convert(value)
        except Invalid as problem:
            self.errors[field] = [str(problem)]
            return cast(T, None)  # placeholder; finish() raises before it is used

    def finish(self) -> None:
        """Raise one ValidationError naming every field that failed."""
        if self.errors:
            raise ValidationError(self.errors)

    # --- lookups within the programme

    def actor(self, value: Any) -> User:
        user = User.objects.filter(
            email__iexact=to_text(value), is_active=True, memberships__programme=self.programme
        ).first()
        if user is None:
            raise Invalid(_("No active member of this programme has this email."))
        return user

    def area(self, value: Any) -> AdminArea:
        area = AdminArea.objects.filter(programme=self.programme, code=to_text(value)).first()
        if area is None:
            raise Invalid(_("No area of this programme has this code."))
        return area

    def cohort(self, value: Any) -> Cohort:
        cohort = Cohort.objects.filter(programme=self.programme, name=to_text(value)).first()
        if cohort is None:
            raise Invalid(_("No cohort of this programme has this name."))
        return cohort

    def household(self, value: Any) -> Household:
        household = Household.objects.filter(programme=self.programme, code=to_text(value)).first()
        if household is None:
            raise Invalid(_("No household of this programme has this code."))
        return household

    def business(self, value: Any) -> Business:
        business = Business.objects.filter(programme=self.programme, code=to_text(value)).first()
        if business is None:
            raise Invalid(_("No business of this programme has this code."))
        return business

    def datetime_value(self, value: Any) -> datetime:
        """An ISO 8601 date-time; without an offset it is read in the programme's timezone."""
        try:
            moment = datetime.fromisoformat(str(value).strip())
        except ValueError:
            raise Invalid(_("Enter a date and time in ISO 8601 format.")) from None
        if timezone.is_naive(moment):
            moment = moment.replace(tzinfo=ZoneInfo(self.programme.timezone))
        return moment


# --- processors: one per target


def process_enrolment(mapping: FormMapping, payload: dict[str, Any]) -> Model:
    """Register the household, then enrol its participant with consent and identity."""
    read = PayloadReader(mapping, payload)
    questions = read.programme.eligibility_questions["questions"]
    actor = read.required("actor_email", read.actor)
    area = read.required("area_code", read.area)
    size = read.required("household_size", to_int)
    cohort = read.required("cohort_name", read.cohort)
    answers = {
        q["key"]: read.required(
            ELIGIBILITY_PREFIX + q["key"], to_bool if q["type"] == "boolean" else to_text
        )
        for q in questions
    }
    first_name = read.required("first_name", to_text)
    last_name = read.required("last_name", to_text)
    sex = read.required("sex", to_text)
    year_of_birth = read.required("year_of_birth", to_int)
    national_id = read.optional("national_id", to_text) or ""
    phone_number = read.optional("phone_number", to_text) or ""
    consent_version = read.required("consent_version", to_text)
    consent_method = read.required("consent_method", to_text)
    obtained_at = read.required("consent_obtained_at", read.datetime_value)
    read.finish()
    household = register_household(
        programme=read.programme, area=area, size=size, eligibility_answers=answers
    )
    has_identity = bool(national_id or phone_number)
    return enrol_participant(
        household=household,
        cohort=cohort,
        person=PersonInput(
            first_name=first_name, last_name=last_name, sex=sex, year_of_birth=year_of_birth
        ),
        identity=IdentityInput(national_id=national_id, phone_number=phone_number)
        if has_identity
        else None,
        consent=ConsentInput(
            consent_version=consent_version,
            obtained_at=obtained_at,
            obtained_by=actor,
            method=consent_method,
        ),
    )


def process_mentor_visit(mapping: FormMapping, payload: dict[str, Any]) -> Model:
    """Record a mentor visit; the service checks the mentor covers the business."""
    read = PayloadReader(mapping, payload)
    mentor = read.required("actor_email", read.actor)
    business = read.required("business_code", read.business)
    visited_on = read.required("visited_on", to_date)
    checklist = {item: read.required(CHECKLIST_PREFIX + item, to_bool) for item in CHECKLIST_ITEMS}
    notes = read.optional("notes", to_text) or ""
    read.finish()
    return record_mentor_visit(
        business=business,
        mentor=mentor,
        visited_on=visited_on,
        checklist=checklist,
        notes=notes,
        source=VisitSource.KOBO,
    )


def process_outcome_survey(mapping: FormMapping, payload: dict[str, Any]) -> Model:
    """Record an outcome survey. An empty children_in_school means not applicable."""
    read = PayloadReader(mapping, payload)
    household = read.required("household_code", read.household)
    survey_round = read.required("round", to_round)
    conducted_on = read.required("conducted_on", to_date)
    monthly_income = read.required("monthly_income", to_decimal)
    monthly_savings = read.required("monthly_savings", to_decimal)
    asset_value = read.required("asset_value", to_decimal)
    food_secure = read.required("food_secure", to_bool)
    children_in_school = read.optional("children_in_school", to_bool)
    read.finish()
    return record_outcome_survey(
        household=household,
        round=survey_round,
        conducted_on=conducted_on,
        monthly_income=monthly_income,
        monthly_savings=monthly_savings,
        asset_value=asset_value,
        food_secure=food_secure,
        children_in_school=children_in_school,
    )


PROCESSORS: dict[Target, Callable[[FormMapping, dict[str, Any]], Model]] = {
    Target.HOUSEHOLD_ENROLMENT: process_enrolment,
    Target.MENTOR_VISIT: process_mentor_visit,
    Target.OUTCOME_SURVEY: process_outcome_survey,
}

RECORD_TYPES: dict[Target, str] = {
    Target.HOUSEHOLD_ENROLMENT: "participant",
    Target.MENTOR_VISIT: "mentor_visit",
    Target.OUTCOME_SURVEY: "outcome_survey",
}
