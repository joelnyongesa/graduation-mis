"""Placeholder; replaced by the screen implementation (ADR 0016)."""

from __future__ import annotations

from typing import Any

from django.http import Http404, HttpRequest, HttpResponse


def mentor_home(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def record_visit(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404
