"""Participants domain: cohorts and households.

Rules that span rows or tables (area level, same programme, answers matching the programme's
questions) are checked in `clean()` and in the services, not by the database (ADR 0008).
"""

from __future__ import annotations

from auditlog.registry import auditlog
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, BaseModel, FieldErrors, Programme
from apps.core.schemas import validate_eligibility_answers


class Cohort(BaseModel):
    """A group of participants enrolled together, sharing a timeline."""

    programme = models.ForeignKey(
        Programme, on_delete=models.PROTECT, related_name="cohorts", verbose_name=_("programme")
    )
    name = models.CharField(_("name"), max_length=100)
    start_date = models.DateField(_("start date"))
    end_date = models.DateField(_("end date"))

    class Meta:
        verbose_name = _("cohort")
        verbose_name_plural = _("cohorts")
        ordering = ["programme", "start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["programme", "name"], name="participants_cohort_programme_name_unique"
            ),
            models.CheckConstraint(
                condition=Q(end_date__gt=F("start_date")),
                name="participants_cohort_end_after_start",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.programme.code})"


class Household(BaseModel):
    """The unit of poverty measurement. Created only by `services.register_household`."""

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="households",
        verbose_name=_("programme"),
    )
    code = models.CharField(_("code"), max_length=20, unique=True, editable=False)
    area = models.ForeignKey(
        AdminArea,
        on_delete=models.PROTECT,
        related_name="households",
        verbose_name=_("area"),
        help_text=_("Must be an area at the programme's lowest level."),
    )
    size = models.PositiveSmallIntegerField(_("household size"))
    eligibility_answers = models.JSONField(_("eligibility answers"))
    eligibility_score = models.PositiveSmallIntegerField(_("eligibility score"))

    class Meta:
        verbose_name = _("household")
        verbose_name_plural = _("households")
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(size__gte=1), name="participants_household_size_min_1"
            ),
            models.CheckConstraint(
                condition=Q(eligibility_score__gte=0),
                name="participants_household_score_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.code

    def clean(self) -> None:
        super().clean()
        if self.programme_id is None or self.area_id is None:
            return  # field validation reports the missing value
        errors: FieldErrors = {}
        if self.area.programme_id != self.programme_id:
            errors["area"] = [_("The area belongs to another programme.")]
        elif not self.area.is_lowest_level:
            errors["area"] = [_("Households must be in an area at the programme's lowest level.")]
        try:
            validate_eligibility_answers(
                self.programme.eligibility_questions, self.eligibility_answers
            )
        except ValidationError as exc:
            errors["eligibility_answers"] = list(exc.messages)
        if errors:
            raise ValidationError(errors)


auditlog.register(Cohort)
auditlog.register(Household)
