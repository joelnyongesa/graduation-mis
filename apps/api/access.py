"""Who may read the API, and for which programme (SPEC.md §7 "Read API", ADR 0013).

Two kinds of client:

- **API key** (`request.auth` is a `ProgrammeAPIKey`): the programme is the key's programme.
- **Signed-in user** (session): names the programme with `?programme=<code>` and needs
  READ_API there. Area-scoped roles are refused even if READ_API is ever granted to them,
  because API reads are programme-wide.

Either way the result is one programme, and every queryset is then filtered by it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.core.exceptions import PermissionDenied
from django.db.models import QuerySet
from rest_framework import exceptions
from rest_framework.permissions import BasePermission

from apps.core.models import Programme, ProgrammeMembership, Role
from apps.core.permissions import AREA_SCOPED_ROLES, ROLE_CAPABILITIES, Capability, require

from .models import ProgrammeAPIKey

if TYPE_CHECKING:
    from rest_framework.request import Request
    from rest_framework.views import APIView

PROGRAMME_PARAM = "programme"

# Roles that may read the API: they hold READ_API and see the whole programme.
API_ROLES = frozenset(
    role
    for role, capabilities in ROLE_CAPABILITIES.items()
    if Capability.READ_API in capabilities and role not in AREA_SCOPED_ROLES
)


def api_key_of(request: Request) -> ProgrammeAPIKey | None:
    """The API key that authenticated the request, if any."""
    auth = request.auth
    return auth if isinstance(auth, ProgrammeAPIKey) else None


def resolve_programme(request: Request) -> Programme:
    """The programme this request reads. Raises PermissionDenied or ValidationError."""
    code = request.query_params.get(PROGRAMME_PARAM, "").strip()
    api_key = api_key_of(request)
    if api_key is not None:
        if code and code != api_key.programme.code:
            raise PermissionDenied
        return api_key.programme
    if not code:
        raise exceptions.ValidationError(
            {PROGRAMME_PARAM: ["Required: the programme code, e.g. ?programme=KEN-GRAD."]}
        )
    programme = Programme.objects.filter(code=code).first()
    if programme is None:
        # Same answer as "no access", so programme codes cannot be probed.
        raise PermissionDenied
    membership = require(request.user, programme, Capability.READ_API)
    if Role(membership.role) not in API_ROLES:
        raise PermissionDenied
    return programme


def programmes_for_client(request: Request) -> QuerySet[Programme]:
    """Programmes the client may read: the key's programme, or the user's API-role programmes."""
    api_key = api_key_of(request)
    if api_key is not None:
        return Programme.objects.filter(pk=api_key.programme_id, is_active=True)
    if not (request.user.is_authenticated and request.user.is_active):
        return Programme.objects.none()
    memberships = ProgrammeMembership.objects.filter(user=request.user, role__in=API_ROLES)
    return Programme.objects.filter(
        is_active=True, pk__in=memberships.values("programme_id")
    ).order_by("code")


class CanReadApi(BasePermission):
    """Grants access when `resolve_programme` succeeds; stores the programme on the request."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if api_key_of(request) is None and not request.user.is_authenticated:
            return False  # DRF answers 401 not_authenticated
        request.programme = resolve_programme(request)  # type: ignore[attr-defined]
        return True


class IsApiClient(BasePermission):
    """Any authenticated client (key or user). For the programme list, which scopes itself."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return api_key_of(request) is not None or bool(request.user.is_authenticated)


class DenyAll(BasePermission):
    """The default for any view that does not declare its permissions: nobody gets in."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return False
