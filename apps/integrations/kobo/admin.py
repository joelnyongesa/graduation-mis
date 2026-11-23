"""Support screens for Kobo ingestion (SPEC.md §10.1 step 7, ADR 0014).

Raw submissions are read-only and never show payload values (enrolments hold personal data);
support staff see the keys, the status and the error per field, and can reprocess.
"""

from __future__ import annotations

from typing import Any

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from .models import FormMapping, RawSubmission, SubmissionStatus
from .services import reprocess_submission, set_ingest_token


@admin.register(FormMapping)
class FormMappingAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["form_slug", "programme", "target", "is_active", "has_token"]
    list_filter = ["programme", "target", "is_active"]
    list_select_related = ["programme"]
    search_fields = ["form_slug"]
    fields = ["programme", "form_slug", "target", "field_map", "is_active"]
    actions = ["rotate_token"]

    @admin.display(boolean=True, description=_("token set"))
    def has_token(self, mapping: FormMapping) -> bool:
        return bool(mapping.token_hash)

    def save_model(self, request: HttpRequest, obj: FormMapping, form: Any, change: bool) -> None:
        super().save_model(request, obj, form, change)
        if not change:
            self._show_token(request, obj, set_ingest_token(obj))

    @admin.action(description=_("Rotate the ingest token (shown once)"))
    def rotate_token(self, request: HttpRequest, queryset: QuerySet[FormMapping]) -> None:
        for mapping in queryset:
            self._show_token(request, mapping, set_ingest_token(mapping))

    def _show_token(self, request: HttpRequest, mapping: FormMapping, token: str) -> None:
        self.message_user(
            request,
            _("Ingest token for %(form)s: %(token)s — copy it now; it cannot be shown again.")
            % {"form": mapping.form_slug, "token": token},
            messages.WARNING,
        )


# Shown read-only; the payload itself is left out (personal data), only its keys.
SUBMISSION_FIELDS = (
    "source",
    "form_slug",
    "submission_uuid",
    "status",
    "error_detail",
    "payload_keys",
    "record_type",
    "record_id",
    "created_at",
    "processed_at",
)


@admin.register(RawSubmission)
class RawSubmissionAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ["created_at", "form_slug", "status", "submission_uuid", "record_type", "errors"]
    list_filter = ["status", "form_slug", "source"]
    search_fields = ["submission_uuid"]
    date_hierarchy = "created_at"
    fields = SUBMISSION_FIELDS
    readonly_fields = SUBMISSION_FIELDS
    actions = ["reprocess_selected"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    @admin.display(description=_("problems"))
    def errors(self, submission: RawSubmission) -> str:
        return ", ".join(sorted(submission.error_detail)) or "—"

    @admin.display(description=_("payload keys (values hidden)"))
    def payload_keys(self, submission: RawSubmission) -> str:
        return ", ".join(sorted(submission.payload)) if isinstance(submission.payload, dict) else ""

    @admin.action(description=_("Reprocess selected (received or rejected only)"))
    def reprocess_selected(self, request: HttpRequest, queryset: QuerySet[RawSubmission]) -> None:
        done = 0
        for submission in queryset.exclude(status=SubmissionStatus.PROCESSED):
            reprocess_submission(submission)
            done += submission.status == SubmissionStatus.PROCESSED
        self.message_user(request, _("%(n)d submission(s) processed.") % {"n": done})
