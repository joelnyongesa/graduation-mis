"""Access for dashboard views: one call per view (SPEC.md §7, ADR 0010, ADR 0015).

`access(request, code, capability)` finds the programme (404 if the code is unknown), requires the
capability (403 otherwise), switches the display timezone to the programme's, and returns what the
templates need to decide which links to show. Templates never decide access; they only hide links
the views would refuse anyway.
"""

from __future__ import annotations

from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.core.models import Programme, ProgrammeMembership
from apps.core.permissions import Capability, capabilities_of, require


@dataclass(frozen=True)
class Access:
    programme: Programme
    membership: ProgrammeMembership
    capabilities: frozenset[Capability]

    def can(self, capability: Capability) -> bool:
        return capability in self.capabilities

    @property
    def links(self) -> dict[str, bool]:
        """Which navigation links to show."""
        c = Capability
        return {
            "records": self.can(c.VIEW_PARTICIPANT_NAMES),
            "visit": self.can(c.RECORD_MENTOR_VISIT),
            "identity": self.can(c.VIEW_IDENTITY_MASKED),
            "reveal": self.can(c.REVEAL_IDENTITY),
            "export_csv": self.can(c.EXPORT_CSV),
            "export_aggregates": self.can(c.EXPORT_AGGREGATES),
            "support": self.can(c.EDIT_PROGRAMME_CONFIG),
        }


def access(request: HttpRequest, code: str, capability: Capability) -> Access:
    """Programme by code, or 404; membership with `capability`, or PermissionDenied (403)."""
    programme = get_object_or_404(Programme, code=code, is_active=True)
    membership = require(request.user, programme, capability)
    timezone.activate(ZoneInfo(programme.timezone))
    return Access(programme, membership, capabilities_of(membership))
