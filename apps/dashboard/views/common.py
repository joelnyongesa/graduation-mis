"""Helpers shared by every dashboard view module (ADR 0015, ADR 0016)."""

from __future__ import annotations

from typing import Any

from django.core.paginator import Page, Paginator
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from apps.integrations.kobo.models import SubmissionStatus
from apps.integrations.kobo.selectors import submissions_for_user

from ..access import Access, initials, short_name

PAGE_SIZE = 25


def paginate(request: HttpRequest, queryset: QuerySet[Any], size: int = PAGE_SIZE) -> Page[Any]:
    """One page of `queryset`; out-of-range page numbers fall back to the nearest page."""
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def is_htmx(request: HttpRequest) -> bool:
    return bool(getattr(request, "htmx", False))


def render_page(
    request: HttpRequest,
    acc: Access,
    template: str,
    context: dict[str, Any] | None = None,
    *,
    partial: str | None = None,
    status: int = 200,
) -> HttpResponse:
    """Render a page inside the app shell. For an HTMX request, render only `partial` if given."""
    full = shell_context(request, acc) | (context or {})
    if partial and is_htmx(request):
        return render(request, partial, full, status=status)
    return render(request, template, full, status=status)


def shell_context(request: HttpRequest, acc: Access) -> dict[str, Any]:
    """What layouts/app.html needs: programme, menus, who is signed in."""
    user = acc.membership.user
    rejected = 0
    if acc.links["support"]:
        rejected = (
            submissions_for_user(request.user, acc.programme)
            .filter(status=SubmissionStatus.REJECTED)
            .count()
        )
    return {
        "acc": acc,
        "programme": acc.programme,
        "links": acc.links,
        "role": acc.membership.role,
        "role_label": acc.role.label,
        "menu": acc.menu,
        "tabs": acc.tabs,
        "more_items": acc.more,
        "active": acc.active,
        "user_short": short_name(user.full_name, user.email),
        "user_initials": initials(user.full_name, user.email),
        "rejected_count": rejected,
    }
