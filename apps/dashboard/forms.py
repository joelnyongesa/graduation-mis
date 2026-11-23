"""Dashboard forms: list filters and the mentor visit form (SPEC.md §12).

Filter forms only narrow querysets the selectors have already scoped; an invalid value is ignored.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea
from apps.livelihoods.models import BusinessStatus
from apps.monitoring.models import CHECKLIST_ITEMS
from apps.participants.models import Cohort

CHECKLIST_LABELS = {
    "business_operating": _("The business is operating"),
    "records_up_to_date": _("Records are up to date"),
    "stock_available": _("Stock is available"),
    "saved_since_last_visit": _("The owner saved since the last visit"),
}


class HouseholdFilterForm(forms.Form):
    q = forms.CharField(label=_("Household code"), required=False, max_length=30)
    area = forms.ModelChoiceField(
        label=_("Area"), queryset=AdminArea.objects.none(), required=False
    )
    cohort = forms.ModelChoiceField(
        label=_("Cohort"), queryset=Cohort.objects.none(), required=False
    )

    def __init__(
        self,
        *args: Any,
        areas: QuerySet[AdminArea],
        cohorts: QuerySet[Cohort],
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.fields["area"].queryset = areas  # type: ignore[attr-defined]
        self.fields["cohort"].queryset = cohorts  # type: ignore[attr-defined]


class BusinessFilterForm(forms.Form):
    q = forms.CharField(label=_("Business code"), required=False, max_length=30)
    status = forms.ChoiceField(
        label=_("Status"),
        choices=[("", _("Any"))] + list(BusinessStatus.choices),
        required=False,
    )


class SubmissionFilterForm(forms.Form):
    status = forms.ChoiceField(
        label=_("Status"),
        choices=[
            ("", _("Any")),
            ("received", _("Received")),
            ("processed", _("Processed")),
            ("rejected", _("Rejected")),
        ],
        required=False,
    )


class MentorVisitForm(forms.Form):
    """One field per checklist item; the service checks dates and the mentor's areas."""

    visited_on = forms.DateField(
        label=_("Date of visit"),
        widget=forms.DateInput(attrs={"type": "date"}),
        initial=timezone.localdate,
    )
    notes = forms.CharField(
        label=_("Notes"),
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text=_("Do not write names, ID numbers or phone numbers here."),
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        for item in CHECKLIST_ITEMS:
            self.fields[f"check_{item}"] = forms.BooleanField(
                label=CHECKLIST_LABELS.get(item, item), required=False
            )

    def checklist(self) -> dict[str, bool]:
        """The checklist as the service expects it."""
        return {item: bool(self.cleaned_data.get(f"check_{item}")) for item in CHECKLIST_ITEMS}
