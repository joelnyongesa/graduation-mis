"""Per-client rate limit (SPEC.md §9): one bucket per API key, or per signed-in user.

Counts live in Django's cache. With the default in-process cache each server process counts on its
own, so the effective limit is the rate times the number of processes (ADR 0013).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework.throttling import SimpleRateThrottle

from .access import api_key_of

if TYPE_CHECKING:
    from rest_framework.request import Request
    from rest_framework.views import APIView


class ClientRateThrottle(SimpleRateThrottle):
    """Rate from API_THROTTLE_RATE (default 120/min)."""

    scope = "client"

    def get_cache_key(self, request: Request, view: APIView) -> str | None:
        api_key = api_key_of(request)
        if api_key is not None:
            ident = f"key:{api_key.prefix}"
        elif request.user.is_authenticated:
            ident = f"user:{request.user.pk}"
        else:
            ident = f"anon:{self.get_ident(request)}"
        return self.cache_format % {"scope": self.scope, "ident": ident}
