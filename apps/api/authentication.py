"""API key authentication: `Authorization: Api-Key <key>` (SPEC.md §9, ADR 0013)."""

from __future__ import annotations

from typing import cast

from django.contrib.auth.models import AnonymousUser
from rest_framework import exceptions
from rest_framework.authentication import BaseAuthentication
from rest_framework.request import Request

from .models import ProgrammeAPIKey

KEYWORD = "Api-Key"


class ApiKeyAuthentication(BaseAuthentication):
    """Authenticates a machine client by its key. The client has no user: `request.user` stays
    anonymous and `request.auth` is the `ProgrammeAPIKey`.

    No `Api-Key` header: returns None, so session authentication can try. A bad, revoked or
    expired key, or one for an inactive programme: 401, without saying which.
    """

    def authenticate(self, request: Request) -> tuple[AnonymousUser, ProgrammeAPIKey] | None:
        header = request.META.get("HTTP_AUTHORIZATION", "")
        keyword, _, key = header.partition(" ")
        if keyword != KEYWORD:
            return None
        try:
            api_key = cast(ProgrammeAPIKey, ProgrammeAPIKey.objects.get_from_key(key.strip()))
        except ProgrammeAPIKey.DoesNotExist:
            raise exceptions.AuthenticationFailed from None
        if api_key.has_expired or not api_key.programme.is_active:
            raise exceptions.AuthenticationFailed
        return AnonymousUser(), api_key

    def authenticate_header(self, request: Request) -> str:
        return KEYWORD
