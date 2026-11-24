"""Forms for the households pages and the enrolment wizard (wireframes 04–06, M05–M07)."""

from __future__ import annotations

from typing import Any, cast

from django import forms
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, Programme
from apps.monitoring.models import SurveyRound
from apps.participants.models import (
    PHONE_PATTERN,
    Cohort,
    ConsentMethod,
    ExitReason,
    ParticipantStatus,
    Sex,
)
from apps.participants.services import RevealReason

STATUS_CHIPS: list[tuple[str, Any]] = [("", _("All")), *ParticipantStatus.choices]
YES_NO = [("yes", _("Yes")), ("no", _("No"))]


class NamedChoiceField(forms.ModelChoiceField):  # type: ignore[type-arg]
    """Options labelled with the record's name only (not its __str__)."""

    def label_from_instance(self, obj: Any) -> str:
        return str(obj.name)


class CohortStartField(forms.ModelChoiceField):  # type: ignore[type-arg]
    """Cohort options as on board 06: "2026-B (starts 01 Dec 2026)"."""

    def label_from_instance(self, obj: Any) -> str:
        return str(_("%(name)s (starts %(date)s)")) % {
            "name": obj.name,
            "date": obj.start_date.strftime("%d %b %Y"),
        }


class HouseholdFilterForm(forms.Form):
    """Search, cohort, area and status. Sent by POST so names never appear in a URL (§8.4)."""

    q = forms.CharField(label=_("Search by code or name"), required=False, max_length=60)
    cohort = NamedChoiceField(
        label=_("Cohort"),
        queryset=Cohort.objects.none(),
        required=False,
        empty_label=_("All cohorts"),
    )
    area = NamedChoiceField(
        label=_("Admin area"), queryset=AdminArea.objects.none(), required=False
    )
    status = forms.ChoiceField(label=_("Status"), choices=STATUS_CHIPS, required=False)

    def __init__(
        self,
        *args: Any,
        areas: QuerySet[AdminArea],
        cohorts: QuerySet[Cohort],
        area_label: str,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        area_field = cast(NamedChoiceField, self.fields["area"])
        area_field.queryset = areas
        area_field.empty_label = str(_("All")) + " " + area_label.lower()
        cast(NamedChoiceField, self.fields["cohort"]).queryset = cohorts


class RevealForm(forms.Form):
    reason = forms.ChoiceField(label=_("Reason"), choices=RevealReason.choices)


class ExitForm(forms.Form):
    reason = forms.ChoiceField(
        label=_("Reason for exit"),
        choices=[c for c in ExitReason.choices if c[0] != ExitReason.CONSENT_WITHDRAWN],
    )
    confirm = forms.BooleanField(
        label=_("I understand this cannot be undone."),
        required=True,
    )


class ConfirmForm(forms.Form):
    confirm = forms.BooleanField(label=_("I understand this cannot be undone."), required=True)


class SurveyForm(forms.Form):
    """An outcome survey entered on the web; usually it arrives from the Kobo form."""

    round = forms.ChoiceField(label=_("Round"), choices=SurveyRound.choices)
    conducted_on = forms.DateField(
        label=_("Conducted on"), widget=forms.DateInput(attrs={"type": "date"})
    )
    monthly_income = forms.DecimalField(label=_("Monthly income"), min_value=0, decimal_places=2)
    monthly_savings = forms.DecimalField(label=_("Monthly savings"), min_value=0, decimal_places=2)
    asset_value = forms.DecimalField(label=_("Assets (total)"), min_value=0, decimal_places=2)
    food_secure = forms.ChoiceField(label=_("Food secure"), choices=YES_NO)
    children_in_school = forms.ChoiceField(
        label=_("Children in school"),
        choices=[*YES_NO, ("na", _("No school-age children"))],
    )


class EnrolForm(forms.Form):
    """All five wizard steps in one form; fields depend on the programme's configuration."""

    # Step 1 · consent
    consent_version = forms.CharField(
        label=_("Consent version"),
        max_length=20,
        widget=forms.TextInput(attrs={"placeholder": _("e.g. v2.1 Kiswahili")}),
    )
    obtained_on = forms.DateField(
        label=_("Obtained on"), widget=forms.DateInput(attrs={"type": "date"})
    )
    method = forms.ChoiceField(
        label=_("Method"),
        choices=ConsentMethod.choices,
        widget=forms.RadioSelect,
        initial=ConsentMethod.VERBAL_RECORDED,
    )
    consent_given = forms.BooleanField(
        label=_("The participant gave informed consent"),
        error_messages={"required": _("A participant cannot be enrolled without consent.")},
    )
    # Step 2 · household
    household_size = forms.IntegerField(label=_("Household size"), min_value=1, max_value=99)
    cohort = CohortStartField(label=_("Cohort"), queryset=Cohort.objects.none())
    # Step 4 · participant
    first_name = forms.CharField(label=_("First name"), max_length=100)
    last_name = forms.CharField(label=_("Last name"), max_length=100)
    sex = forms.ChoiceField(label=_("Sex"), choices=Sex.choices)
    year_of_birth = forms.IntegerField(label=_("Year of birth"), min_value=1900)
    national_id = forms.CharField(label=_("National ID"), max_length=32, required=False)
    phone_number = forms.RegexField(
        label=_("Phone number"),
        regex=PHONE_PATTERN,
        required=False,
        error_messages={"invalid": _("Use international format, e.g. +254700000000.")},
    )

    def __init__(self, *args: Any, programme: Programme, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.programme = programme
        today = timezone.localdate()
        self.fields["obtained_on"].initial = today
        self.fields["year_of_birth"].widget.attrs["max"] = today.year
        cast(CohortStartField, self.fields["cohort"]).queryset = Cohort.objects.filter(
            programme=programme
        ).order_by("-start_date")
        # Step 2 · one select per admin level; the last one is the household's area.
        self.level_fields: list[str] = []
        for level, name in enumerate(programme.admin_level_names):
            key = f"area_{level}"
            self.level_fields.append(key)
            self.fields[key] = forms.ModelChoiceField(
                label=name,
                queryset=AdminArea.objects.filter(programme=programme, level=level),
                empty_label=_("Choose…"),
            )
        # Step 3 · one field per eligibility question.
        self.question_fields: list[str] = []
        for q in programme.eligibility_questions.get("questions", []):
            key = f"q_{q['key']}"
            self.question_fields.append(key)
            if q["type"] == "boolean":
                choices = [("", _("Choose…")), ("no", _("No")), ("yes", _("Yes"))]
            else:
                choices = [("", _("Choose…"))] + [(o["value"], o["label"]) for o in q["options"]]
            self.fields[key] = forms.ChoiceField(label=q["label"], choices=choices)

    def clean(self) -> dict[str, Any]:
        data = super().clean() or {}
        # The chosen areas must form one chain from the top level down.
        parent = None
        for key in self.level_fields:
            area = data.get(key)
            if area is None:
                break
            if parent is not None and area.parent_id != parent.pk:
                self.add_error(key, _("Choose an area inside the one above."))
                break
            parent = area
        obtained = data.get("obtained_on")
        if obtained and obtained > timezone.localdate():
            self.add_error("obtained_on", _("Consent cannot be obtained in the future."))
        return data

    @property
    def area(self) -> AdminArea | None:
        """The lowest-level area chosen, once the form is valid."""
        return self.cleaned_data.get(self.level_fields[-1]) if self.level_fields else None

    def answers(self) -> dict[str, Any]:
        """The eligibility answers in the shape the programme's schema expects."""
        result: dict[str, Any] = {}
        for q in self.programme.eligibility_questions.get("questions", []):
            value = self.cleaned_data.get(f"q_{q['key']}")
            result[q["key"]] = value == "yes" if q["type"] == "boolean" else value
        return result
