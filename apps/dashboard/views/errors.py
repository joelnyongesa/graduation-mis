"""Error pages in the design's access and error states (wireframe 16, M14).

Messages say what happened and what to do next; they never show personal data or a stack trace.
A server error gets a short reference that is also written to the log, so support can find it.
"""

from __future__ import annotations

import logging
import secrets

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _

logger = logging.getLogger(__name__)


def _state(request: HttpRequest, status: int, **context: str) -> HttpResponse:
    return render(request, "errors/state.html", context, status=status)


def forbidden(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return _state(
        request,
        403,
        heading=_("You don’t have access to this page"),
        message=_(
            "Your role in this programme can’t open this page. "
            "Ask your Programme Admin if you need access."
        ),
        icon="lock",
        ill_bg="var(--info-bg)",
        ill_fg="var(--info)",
    )


def not_found(request: HttpRequest, exception: Exception | None = None) -> HttpResponse:
    return _state(
        request,
        404,
        heading=_("This page doesn’t exist"),
        message=_(
            "The link may be old, or the record is outside the areas you can see. "
            "Go back to your home page and look it up from there."
        ),
        icon="search",
        ill_bg="var(--chip-soft)",
        ill_fg="var(--primary)",
    )


def server_error(request: HttpRequest) -> HttpResponse:
    reference = secrets.token_hex(3)
    logger.error("Server error, reference %s, path %s", reference, request.path)
    return _state(
        request,
        500,
        heading=_("Something went wrong on our side"),
        message=_("Please try again, or contact support and give them the reference below."),
        reference=reference,
        icon="alert",
        ill_bg="var(--crit-bg)",
        ill_fg="var(--crit)",
    )
