"""Placeholder; replaced by the screen implementation (ADR 0016)."""

from __future__ import annotations

from typing import Any

from django.http import Http404, HttpRequest, HttpResponse


def submissions(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404
