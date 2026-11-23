"""One error format for every API error (SPEC.md §9):

{"error": {"code": "...", "message": "...", "details": {...}}}
"""

from __future__ import annotations

from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

VALIDATION_MESSAGE = "The request is not valid."


def _as_api_exception(exc: Exception) -> exceptions.APIException:
    if isinstance(exc, exceptions.APIException):
        return exc
    if isinstance(exc, Http404):
        return exceptions.NotFound()
    if isinstance(exc, PermissionDenied):
        return exceptions.PermissionDenied()
    return exceptions.APIException()


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Reshape DRF's error responses. Anything DRF does not handle (a real bug) is left to Django,
    which answers 500 without details."""
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    api_exc = _as_api_exception(exc)
    if isinstance(api_exc, exceptions.ValidationError):
        detail = api_exc.detail
        code = "validation_error"
        message = VALIDATION_MESSAGE
        details = detail if isinstance(detail, dict) else {"non_field_errors": detail}
    else:
        code = str(api_exc.default_code)
        message = str(api_exc.detail)
        details = {}
    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response
