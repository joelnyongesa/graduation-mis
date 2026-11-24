"""Access for dashboard views: one call per view (SPEC.md §7, ADR 0010, ADR 0015).

`access(request, code, capability)` finds the programme (404 if the code is unknown), requires the
capability (403 otherwise), switches the display timezone to the programme's, and returns what the
templates need: which links to show, the side menu, the phone tab bar and who is signed in.
Templates never decide access; they only hide links the views would refuse anyway.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from apps.core.models import Programme, ProgrammeMembership, Role
from apps.core.permissions import (
    AGGREGATE_ONLY_ROLES,
    AREA_SCOPED_ROLES,
    Capability,
    capabilities_of,
    require,
)


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str | Promise
    url: str
    icon: str


@dataclass(frozen=True)
class Access:
    programme: Programme
    membership: ProgrammeMembership
    capabilities: frozenset[Capability]
    active: str = field(default="", compare=False)

    def can(self, capability: Capability) -> bool:
        return capability in self.capabilities

    @property
    def role(self) -> Role:
        return Role(self.membership.role)

    @property
    def is_mentor(self) -> bool:
        return self.role in AREA_SCOPED_ROLES

    @property
    def is_aggregate_only(self) -> bool:
        return self.role in AGGREGATE_ONLY_ROLES

    @property
    def links(self) -> dict[str, bool]:
        """Which actions and links to show."""
        c = Capability
        return {
            "records": self.can(c.VIEW_PARTICIPANT_NAMES),
            "visit": self.can(c.RECORD_MENTOR_VISIT),
            "identity": self.can(c.VIEW_IDENTITY_MASKED),
            "reveal": self.can(c.REVEAL_IDENTITY),
            "enrol": self.can(c.ENROL_PARTICIPANT),
            "disburse": self.can(c.RECORD_DISBURSEMENT),
            "graduate": self.can(c.GRADUATE_HOUSEHOLD),
            "export_csv": self.can(c.EXPORT_CSV),
            "export_aggregates": self.can(c.EXPORT_AGGREGATES),
            "support": self.can(c.EDIT_PROGRAMME_CONFIG),
        }

    def _url(self, name: str) -> str:
        return reverse(f"dashboard:{name}", args=[self.programme.code])

    def _item(self, key: str) -> MenuItem:
        items = {
            "overview": (_("Overview"), "overview", "home"),
            "mentor": (_("Home"), "mentor-home", "home"),
            "households": (_("Households"), "households", "households"),
            "businesses": (_("Businesses"), "businesses", "businesses"),
            "savings": (_("Savings groups"), "savings-groups", "savings"),
            "graduation": (_("Graduation"), "graduation", "graduation"),
            "submissions": (_("Raw submissions"), "submissions", "inbox"),
            "visit": (_("New visit"), "visit-new", "visit"),
        }
        label, name, icon = items[key]
        return MenuItem(key, label, self._url(name), icon)

    @property
    def menu(self) -> list[MenuItem]:
        """The side menu, by role (wireframe boards 03–12)."""
        if self.is_aggregate_only:
            return [self._item("overview")]
        keys = ["mentor"] if self.is_mentor else ["overview"]
        keys += ["households", "businesses", "savings"]
        if self.links["graduate"]:
            keys.append("graduation")
        if self.links["visit"]:
            keys.append("visit")
        if self.links["support"]:
            keys.append("submissions")
        return [self._item(k) for k in keys]

    @property
    def tabs(self) -> list[MenuItem]:
        """The phone tab bar; the rest of the menu goes in the More sheet (boards M03, M04, 13)."""
        if self.is_aggregate_only:
            return [self._item("overview")]
        if self.is_mentor:
            return [self._item("mentor"), self._item("visit"), self._item("businesses")]
        keys = ["overview", "households", "businesses"]
        if self.links["graduate"]:
            keys.append("graduation")
        return [self._item(k) for k in keys]

    @property
    def more(self) -> list[MenuItem]:
        """Menu items that do not fit in the tab bar."""
        tab_keys = {t.key for t in self.tabs}
        return [m for m in self.menu if m.key not in tab_keys]


def access(request: HttpRequest, code: str, capability: Capability, *, active: str = "") -> Access:
    """Programme by code, or 404; membership with `capability`, or PermissionDenied (403)."""
    programme = get_object_or_404(Programme, code=code, is_active=True)
    membership = require(request.user, programme, capability)
    timezone.activate(ZoneInfo(programme.timezone))
    return Access(programme, membership, capabilities_of(membership), active)


def initials(name: str, email: str) -> str:
    """Two letters for an avatar: from the full name, else the email."""
    parts = [p for p in name.split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return email[:2].upper()


def short_name(name: str, email: str) -> str:
    """ "Amina W." from "Amina Wanjiru"; the email if there is no name."""
    parts = [p for p in name.split() if p]
    if len(parts) >= 2:
        return f"{parts[0]} {parts[-1][0]}."
    return parts[0] if parts else email
