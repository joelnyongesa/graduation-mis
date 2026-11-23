"""Display filters for the dashboard (SPEC.md §18: money as "KES 1,234.00")."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django import template

from apps.dashboard.selectors import Figure

register = template.Library()

SUPPRESSED = "<5"


@register.filter
def money(value: Decimal | None, currency: str) -> str:
    """`KES 1,234.00`; an em dash when the value is hidden or missing."""
    if value is None:
        return "—"
    return f"{currency} {value:,.2f}"


@register.filter
def figure(value: Figure | int | None) -> str:
    """A count, or "<5" when it is suppressed for small groups (ADR 0011)."""
    if isinstance(value, Figure):
        return SUPPRESSED if value.value is None else f"{value.value:,}"
    if value is None:
        return SUPPRESSED
    return f"{value:,}"


@register.filter
def percent(value: Decimal | None) -> str:
    return "—" if value is None else f"{value}%"


@register.filter
def label(value: Any) -> str:
    """A choice value as words: "loan_issued" → "Loan issued"."""
    return str(value).replace("_", " ").capitalize()
