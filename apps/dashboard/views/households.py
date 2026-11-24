"""Placeholder; replaced by the screen implementation (ADR 0016)."""

from __future__ import annotations

from typing import Any

from django.http import Http404, HttpRequest, HttpResponse


def household_list(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def household_detail(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def add_survey(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def consent_history(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def reveal(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def withdraw_consent(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404


def exit_participant(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
    raise Http404
