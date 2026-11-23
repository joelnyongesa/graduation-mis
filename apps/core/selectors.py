"""Permission-scoped reads for core, and the area-scoping helpers other apps use (ADR 0010)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Model, Q, QuerySet

from .models import MAX_ADMIN_LEVELS, AdminArea, Programme, ProgrammeMembership, Role
from .permissions import AREA_SCOPED_ROLES, Capability, capabilities_of, get_membership

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from .models import User


def _lookup(field: str, depth: int) -> str:
    parts = ([field] if field else []) + ["parent"] * depth
    return "__".join(parts or ["pk"]) + "__in"


def area_subtree_q(areas: QuerySet[AdminArea] | list[AdminArea], *, field: str) -> Q:
    """Match rows whose area is one of `areas` or lies anywhere below one of them.

    `field` is the path from the queried model to its area, fixed in code (e.g. "area" for a
    household, "household__area" for a participant, "" for AdminArea itself). Never pass user
    input. The tree is at most MAX_ADMIN_LEVELS deep, so one OR per level covers every descendant
    in a single query.
    """
    q = Q()
    for depth in range(MAX_ADMIN_LEVELS):
        q |= Q(**{_lookup(field, depth): areas})
    return q


def membership_with(
    user: User | AnonymousUser, programme: Programme, capability: Capability
) -> ProgrammeMembership | None:
    """The user's membership if it grants `capability`, else None. For selectors that return
    nothing (rather than raise) when access is missing."""
    membership = get_membership(user, programme)
    if capability not in capabilities_of(membership):
        return None
    return membership


def scope_to_membership[M: Model](
    queryset: QuerySet[M], membership: ProgrammeMembership, *, area_field: str
) -> QuerySet[M]:
    """Limit `queryset` to the membership's areas if its role is area-scoped; else unchanged.

    The caller must already have filtered `queryset` by programme.
    """
    if Role(membership.role) not in AREA_SCOPED_ROLES:
        return queryset
    return queryset.filter(area_subtree_q(membership.areas.all(), field=area_field))


def areas_for_user(user: User | AnonymousUser, programme: Programme) -> QuerySet[AdminArea]:
    """The programme's areas the user may see: all for most roles, own subtrees for mentors.

    Area names are not personal data, so Government Viewers see every area (to read aggregates).
    """
    membership = get_membership(user, programme)
    if membership is None:
        return AdminArea.objects.none()
    areas = AdminArea.objects.filter(programme=programme).select_related("parent")
    return scope_to_membership(areas, membership, area_field="")
