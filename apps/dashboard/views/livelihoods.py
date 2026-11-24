"""Placeholder; replaced by the screen implementation (ADR 0016)."""

from __future__ import annotations

from typing import Any

from django.http import Http404, HttpRequest, HttpResponse


def business_list(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def business_detail(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def record_tranche(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def change_status(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def savings_groups(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def savings_group_detail(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404
