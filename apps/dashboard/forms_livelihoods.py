"""Forms for the livelihoods and Field Mentor pages (wireframes 07, 08, 09, 13, 14)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from django import forms
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _

from apps.livelihoods.models import Business, BusinessStatus, BusinessType
from apps.monitoring.models import CHECKLIST_LABELS

YES_NO = [("yes", _("Yes")), ("no", _("No"))]


class BusinessFilterForm(forms.Form):
    """Search and the status / type chips. Invalid values are ignored by the view."""

    q = forms.CharField(required=False, max_length=60)
    status = forms.ChoiceField(choices=[("", "")] + list(BusinessStatus.choices), required=False)
    type = forms.ChoiceField(choices=[("", "")] + list(BusinessType.choices), required=False)


class AmountField(forms.DecimalField):
    """A money amount that also accepts thousands separators ("15,000")."""

    def to_python(self, value: Any) -> Decimal | None:  # type: ignore[override]  # stubs say int
        if isinstance(value, str):
            value = value.replace(",", "").replace(" ", "")
        result: Decimal | None = super().to_python(value)
        return result


class TrancheForm(forms.Form):
    amount = AmountField(
        label=_("Amount"), max_digits=14, decimal_places=2, min_value=Decimal("0.01")
    )
    disbursed_on = forms.DateField(
        label=_("Disbursed on"), widget=forms.DateInput(attrs={"type": "date"})
    )


class StatusForm(forms.Form):
    status = forms.ChoiceField(label=_("Status"), choices=BusinessStatus.choices)


class BusinessChoiceField(forms.ModelChoiceField):  # type: ignore[type-arg]
    """Options read "Mama Grace Kiosk · KEN-2026-000102", as on board 14."""

    def label_from_instance(self, obj: Business) -> str:
        return f"{obj.name} · {obj.code}"


class MentorVisitForm(forms.Form):
    """Board 14: business, date, five yes/no answers, status after the visit, notes."""

    business = BusinessChoiceField(label=_("Business"), queryset=Business.objects.none())
    visited_on = forms.DateField(
        label=_("Visit date"), widget=forms.DateInput(attrs={"type": "date"})
    )
    status = forms.ChoiceField(
        label=_("Business status after visit"), choices=BusinessStatus.choices
    )
    notes = forms.CharField(
        label=_("Notes"),
        required=False,
        widget=forms.Textarea(
            attrs={"placeholder": _("What you saw and agreed. No ID numbers or phone numbers.")}
        ),
    )

    def __init__(self, *args: Any, businesses: QuerySet[Business], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        cast(BusinessChoiceField, self.fields["business"]).queryset = businesses
        for item, label in CHECKLIST_LABELS.items():
            self.fields[f"check_{item}"] = forms.ChoiceField(
                label=label,
                choices=YES_NO,
                widget=forms.RadioSelect,
                error_messages={"required": _("Answer yes or no.")},
            )

    def checklist_fields(self) -> list[forms.BoundField]:
        return [self[f"check_{item}"] for item in CHECKLIST_LABELS]

    def answered(self) -> int:
        """How many checklist questions have an answer in the submitted data."""
        if not self.is_bound:
            return 0
        return sum(
            1 for item in CHECKLIST_LABELS if self.data.get(f"check_{item}") in ("yes", "no")
        )

    def checklist(self) -> dict[str, bool]:
        return {item: self.cleaned_data[f"check_{item}"] == "yes" for item in CHECKLIST_LABELS}
