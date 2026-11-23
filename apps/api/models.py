"""API keys for machine clients, each bound to one programme (SPEC.md §9, ADR 0013)."""

from __future__ import annotations

from auditlog.registry import auditlog
from django.db import models
from django.utils.translation import gettext_lazy as _
from rest_framework_api_key.models import AbstractAPIKey

from apps.core.models import Programme


class ProgrammeAPIKey(AbstractAPIKey):
    """A read-only API key for one programme. Only a hash of the key is stored.

    Inherits its primary key, name, created, revoked and expiry_date from the library model,
    so unlike our other models it has no UUID key or updated_at (ADR 0013).
    """

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="api_keys",
        verbose_name=_("programme"),
    )


# Audit who created or revoked a key; never the hash.
auditlog.register(ProgrammeAPIKey, exclude_fields=["hashed_key", "id"])
