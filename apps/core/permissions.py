"""Who may do what in a programme: the capability matrix of SPEC.md §7 (ADR 0010).

Joel-owned module (SPEC.md §2): the tests in tests/core/test_permissions.py came first.

Two kinds of rule live in two places:

- *May this role do this at all?* — answered here, by `has_capability` and `require`.
- *Which records?* — answered by the selectors (`*_for_user`), which filter by programme and, for
  roles in `AREA_SCOPED_ROLES`, by the user's assigned area subtrees. A capability that §7 marks
  "own areas" is granted below; the selector applies the limit.

Everything is denied by default: no active user, no active programme or no membership means no
capabilities. Superusers are not special here; they administer the system in the Django admin.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import TYPE_CHECKING

from django.core.exceptions import PermissionDenied

from .models import Programme, ProgrammeMembership, Role

if TYPE_CHECKING:
    from django.contrib.auth.models import AnonymousUser

    from .models import User


class Capability(StrEnum):
    """One member per row of the table in SPEC.md §7."""

    EDIT_PROGRAMME_CONFIG = "edit_programme_config"
    MANAGE_MEMBERSHIPS = "manage_memberships"
    VIEW_PARTICIPANT_NAMES = "view_participant_names"
    VIEW_IDENTITY_MASKED = "view_identity_masked"
    REVEAL_IDENTITY = "reveal_identity"
    ENROL_PARTICIPANT = "enrol_participant"
    RECORD_MENTOR_VISIT = "record_mentor_visit"
    RECORD_DISBURSEMENT = "record_disbursement"
    VIEW_DASHBOARD = "view_dashboard"
    EXPORT_CSV = "export_csv"
    EXPORT_AGGREGATES = "export_aggregates"
    READ_API = "read_api"
    GRADUATE_HOUSEHOLD = "graduate_household"  # not in §7; added by ADR 0012


_C = Capability

ROLE_CAPABILITIES: Mapping[Role, frozenset[Capability]] = {
    Role.PROGRAMME_ADMIN: frozenset(
        {
            _C.EDIT_PROGRAMME_CONFIG,
            _C.MANAGE_MEMBERSHIPS,
            _C.VIEW_PARTICIPANT_NAMES,
            _C.VIEW_IDENTITY_MASKED,
            _C.REVEAL_IDENTITY,
            _C.ENROL_PARTICIPANT,
            _C.RECORD_DISBURSEMENT,
            _C.VIEW_DASHBOARD,
            _C.EXPORT_CSV,
            _C.EXPORT_AGGREGATES,
            _C.READ_API,
            _C.GRADUATE_HOUSEHOLD,
        }
    ),
    Role.ME_OFFICER: frozenset(
        {
            _C.VIEW_PARTICIPANT_NAMES,
            _C.VIEW_IDENTITY_MASKED,
            _C.REVEAL_IDENTITY,
            _C.ENROL_PARTICIPANT,
            _C.RECORD_DISBURSEMENT,
            _C.VIEW_DASHBOARD,
            _C.EXPORT_CSV,
            _C.EXPORT_AGGREGATES,
            _C.READ_API,
            _C.GRADUATE_HOUSEHOLD,
        }
    ),
    # Own areas only: the selectors limit every query to the mentor's area subtrees.
    Role.FIELD_MENTOR: frozenset(
        {
            _C.VIEW_PARTICIPANT_NAMES,
            _C.RECORD_MENTOR_VISIT,
            _C.VIEW_DASHBOARD,
        }
    ),
    # Aggregates only: dashboards and exports are suppressed for this role (ADR 0011).
    Role.GOVERNMENT_VIEWER: frozenset(
        {
            _C.VIEW_DASHBOARD,
            _C.EXPORT_AGGREGATES,
        }
    ),
}

AREA_SCOPED_ROLES: frozenset[Role] = frozenset({Role.FIELD_MENTOR})
AGGREGATE_ONLY_ROLES: frozenset[Role] = frozenset({Role.GOVERNMENT_VIEWER})


def get_membership(user: User | AnonymousUser, programme: Programme) -> ProgrammeMembership | None:
    """The user's membership of an active programme, or None. Not cached: changes apply at once."""
    if not user.is_authenticated or not user.is_active or not programme.is_active:
        return None
    return ProgrammeMembership.objects.filter(user=user, programme=programme).first()


def capabilities_of(membership: ProgrammeMembership | None) -> frozenset[Capability]:
    """The capabilities a membership grants; none for no membership."""
    if membership is None:
        return frozenset()
    return ROLE_CAPABILITIES.get(Role(membership.role), frozenset())


def has_capability(
    user: User | AnonymousUser, programme: Programme, capability: Capability
) -> bool:
    """True if the user's role in the programme grants the capability."""
    return capability in capabilities_of(get_membership(user, programme))


def require(
    user: User | AnonymousUser, programme: Programme, capability: Capability
) -> ProgrammeMembership:
    """Return the user's membership, or raise PermissionDenied if it lacks the capability."""
    membership = get_membership(user, programme)
    if membership is None or capability not in capabilities_of(membership):
        raise PermissionDenied
    return membership
