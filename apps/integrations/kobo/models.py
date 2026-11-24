"""Kobo/ODK form mappings and the raw submission store (SPEC.md §10.1, ADR 0006, ADR 0014)."""

from __future__ import annotations

from auditlog.registry import auditlog
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel, Programme

from .fields import Target, field_map_error_dict

__all__ = ["FormMapping", "RawSubmission", "Source", "SubmissionStatus", "Target"]


class FormMapping(BaseModel):
    """How one Kobo form feeds one programme: the URL slug, what it creates and the field map.

    Only a SHA-256 hash of the ingest token is kept (`services.set_ingest_token`).
    """

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="form_mappings",
        verbose_name=_("programme"),
    )
    form_slug = models.SlugField(
        _("form slug"), max_length=50, unique=True, help_text=_("Used in the webhook URL.")
    )
    target = models.CharField(_("creates"), max_length=30, choices=Target.choices)
    field_map = models.JSONField(
        _("field map"), help_text=_('Our field → payload key, e.g. {"visited_on": "visit/date"}.')
    )
    token_hash = models.CharField(_("token hash"), max_length=64, blank=True, editable=False)
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        ordering = ["form_slug"]
        constraints = [
            models.CheckConstraint(
                condition=Q(target__in=Target.values), name="kobo_formmapping_target_valid"
            ),
        ]

    def __str__(self) -> str:
        return self.form_slug

    def clean(self) -> None:
        super().clean()
        if self.programme_id is None or self.target not in Target.values:
            return  # field errors for these are reported by full_clean
        errors = field_map_error_dict(self.field_map, Target(self.target), self.programme)
        if errors:
            raise ValidationError(errors)


class Source(models.TextChoices):
    KOBO = "kobo", _("KoboToolbox/ODK")


class SubmissionStatus(models.TextChoices):
    RECEIVED = "received", _("Received")
    PROCESSED = "processed", _("Processed")
    REJECTED = "rejected", _("Rejected")


class RawSubmission(BaseModel):
    """An inbound payload, stored before any processing. Not audit-logged: it is itself a log."""

    source = models.CharField(_("source"), max_length=20, choices=Source.choices)
    form_slug = models.CharField(_("form slug"), max_length=50)
    mapping = models.ForeignKey(
        FormMapping,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submissions",
        verbose_name=_("form mapping"),
    )
    # NULL means the payload carried no UUID; NULLs never collide in the unique constraint.
    submission_uuid = models.CharField(  # noqa: DJ001
        _("submission UUID"), max_length=100, null=True, blank=True
    )
    payload = models.JSONField(_("payload"))
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=SubmissionStatus.choices,
        default=SubmissionStatus.RECEIVED,
    )
    error_detail = models.JSONField(_("error detail"), default=dict, blank=True)
    processed_at = models.DateTimeField(_("processed at"), null=True, blank=True)
    record_type = models.CharField(_("record type"), max_length=30, blank=True)
    record_id = models.UUIDField(_("record id"), null=True, blank=True)
    # Repeats of this UUID are not stored (ADR 0014); they are only counted, for the support page.
    duplicate_count = models.PositiveIntegerField(_("duplicates received"), default=0)
    last_duplicate_at = models.DateTimeField(_("last duplicate at"), null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "submission_uuid"], name="kobo_rawsubmission_unique_uuid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=SubmissionStatus.values),
                name="kobo_rawsubmission_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(source__in=Source.values), name="kobo_rawsubmission_source_valid"
            ),
        ]
        indexes = [models.Index(fields=["status", "form_slug"])]

    def __str__(self) -> str:
        return f"{self.form_slug} {self.submission_uuid or '(no uuid)'}"


auditlog.register(FormMapping, exclude_fields=["token_hash"])
