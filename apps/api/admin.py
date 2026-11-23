"""Admin for programme API keys. The key is shown once, on creation; only its hash is kept."""

from django.contrib import admin
from rest_framework_api_key.admin import APIKeyModelAdmin
from rest_framework_api_key.models import APIKey

from .models import ProgrammeAPIKey

# The library's own key model is not bound to a programme and must never be used (ADR 0013).
admin.site.unregister(APIKey)


@admin.register(ProgrammeAPIKey)
class ProgrammeAPIKeyAdmin(APIKeyModelAdmin):
    list_display = (*APIKeyModelAdmin.list_display, "programme")  # type: ignore[assignment]
    list_filter = ("programme", "revoked")  # type: ignore[assignment]
    list_select_related = ("programme",)
