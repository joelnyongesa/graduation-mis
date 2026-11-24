"""Display filters for the dashboard (SPEC.md §18: money as "KES 1,234.00"; ADR 0016)."""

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
def amount(value: Decimal | int | None) -> str:
    """A money figure without currency or decimals, as the wireframe cards show it: `1,284,500`."""
    if value is None:
        return "—"
    return f"{Decimal(value).quantize(Decimal('1')):,}"


@register.filter
def compact(value: Decimal | int | None) -> str:
    """Short money figure for phone cards (wireframe M03): `1.28M`, `402K`, `950`."""
    if value is None:
        return "—"
    number = Decimal(value)
    if number >= 1_000_000:
        return f"{(number / 1_000_000).quantize(Decimal('0.01')).normalize():f}M"
    if number >= 1_000:
        return f"{(number / 1_000).quantize(Decimal('1')):f}K"
    return f"{number.quantize(Decimal('1')):f}"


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
    """`41.5%`; an em dash when there is no rate."""
    return "—" if value is None else f"{value}%"


@register.filter
def pct(value: Decimal | None) -> str:
    """A whole-number rate: `57%`; an em dash when there is no rate."""
    return "—" if value is None else f"{Decimal(value).quantize(Decimal('1'))}%"


@register.filter
def pct_width(value: Decimal | None) -> str:
    """A CSS width for a meter: `57%`; `0%` when there is no rate."""
    return "0%" if value is None else f"{Decimal(value).quantize(Decimal('0.1'))}%"


@register.filter
def label(value: Any) -> str:
    """A choice value as words: "loan_issued" → "Loan issued"."""
    return str(value).replace("_", " ").capitalize()
