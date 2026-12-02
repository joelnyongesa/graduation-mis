"""Monitoring domain: outcome surveys, graduation criteria and mentor visits (SPEC.md §6.4).

Single-row rules are database constraints; rules that need the current date or other rows are
checked in the services (ADR 0008).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from auditlog.registry import auditlog
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import BaseModel, FieldErrors, Programme, User
from apps.livelihoods.models import Business
from apps.participants.models import Household

NOT_NEGATIVE = [MinValueValidator(Decimal("0"))]


class SurveyRound(models.TextChoices):
    BASELINE = "baseline", _("Baseline")
    MIDLINE = "midline", _("Midline")
    ENDLINE = "endline", _("Endline")


class OutcomeSurvey(BaseModel):
    """One round of outcome measurement for a household. Created by
    `services.record_outcome_survey`."""

    household = models.ForeignKey(
        Household,
        on_delete=models.PROTECT,
        related_name="outcome_surveys",
        verbose_name=_("household"),
    )
    round = models.CharField(_("round"), max_length=10, choices=SurveyRound.choices)
    conducted_on = models.DateField(_("conducted on"))
    monthly_income = models.DecimalField(
        _("monthly income"), max_digits=14, decimal_places=2, validators=NOT_NEGATIVE
    )
    monthly_savings = models.DecimalField(
        _("monthly savings"), max_digits=14, decimal_places=2, validators=NOT_NEGATIVE
    )
    asset_value = models.DecimalField(
        _("asset value"), max_digits=14, decimal_places=2, validators=NOT_NEGATIVE
    )
    food_secure = models.BooleanField(_("food secure"))
    children_in_school = models.BooleanField(
        _("children in school"),
        null=True,
        blank=True,
        help_text=_("Empty when the household has no school-age children."),
    )

    class Meta:
        verbose_name = _("outcome survey")
        verbose_name_plural = _("outcome surveys")
        ordering = ["-conducted_on"]
        constraints = [
            models.UniqueConstraint(
                fields=["household", "round"],
                name="monitoring_outcomesurvey_household_round_unique",
            ),
            models.CheckConstraint(
                condition=Q(round__in=SurveyRound.values),
                name="monitoring_outcomesurvey_round_valid",
            ),
            models.CheckConstraint(
                condition=Q(monthly_income__gte=0),
                name="monitoring_outcomesurvey_income_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(monthly_savings__gte=0),
                name="monitoring_outcomesurvey_savings_not_negative",
            ),
            models.CheckConstraint(
                condition=Q(asset_value__gte=0),
                name="monitoring_outcomesurvey_assets_not_negative",
            ),
        ]

    def __str__(self) -> str:
        # Codes only: str() ends up in logs, audit entries and admin breadcrumbs.
        return f"{self.household.code} {self.round}"


class Metric(models.TextChoices):
    """The whitelist of metrics a graduation criterion may test (SPEC.md §6.4)."""

    MONTHLY_INCOME = "monthly_income", _("Monthly income")
    MONTHLY_SAVINGS = "monthly_savings", _("Monthly savings")
    ASSET_VALUE = "asset_value", _("Asset value")
    FOOD_SECURE = "food_secure", _("Food secure")
    CHILDREN_IN_SCHOOL = "children_in_school", _("Children in school")
    HAS_ACTIVE_BUSINESS = "has_active_business", _("Has an active business")
    IS_SAVINGS_GROUP_MEMBER = "is_savings_group_member", _("Is a savings group member")


class Operator(models.TextChoices):
    GTE = "gte", _("at least (≥)")
    LTE = "lte", _("at most (≤)")
    EQ = "eq", _("equal to (=)")
    IS_TRUE = "is_true", _("is true")


BOOLEAN_METRICS: frozenset[Metric] = frozenset(
    {
        Metric.FOOD_SECURE,
        Metric.CHILDREN_IN_SCHOOL,
        Metric.HAS_ACTIVE_BUSINESS,
        Metric.IS_SAVINGS_GROUP_MEMBER,
    }
)
NUMERIC_METRICS: frozenset[Metric] = frozenset(
    {Metric.MONTHLY_INCOME, Metric.MONTHLY_SAVINGS, Metric.ASSET_VALUE}
)

_OPERATOR_SYMBOLS: dict[str, str] = {Operator.GTE: "≥", Operator.LTE: "≤", Operator.EQ: "="}


class GraduationCriterion(BaseModel):
    """A configurable rule a household must meet to graduate. Edited in the Django admin.

    Yes/no metrics use `is_true` with no value; number metrics use ≥, ≤ or = with a value.
    """

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="graduation_criteria",
        verbose_name=_("programme"),
    )
    metric = models.CharField(_("metric"), max_length=30, choices=Metric.choices)
    operator = models.CharField(_("operator"), max_length=10, choices=Operator.choices)
    value = models.DecimalField(
        _("value"),
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        validators=NOT_NEGATIVE,
        help_text=_("Required for ≥, ≤ and =; empty for 'is true'."),
    )
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        verbose_name = _("graduation criterion")
        verbose_name_plural = _("graduation criteria")
        ordering = ["programme", "metric"]
        constraints = [
            models.CheckConstraint(
                condition=Q(metric__in=Metric.values),
                name="monitoring_graduationcriterion_metric_valid",
            ),
            models.CheckConstraint(
                condition=Q(operator__in=Operator.values),
                name="monitoring_graduationcriterion_operator_valid",
            ),
            # A value if and only if the operator compares numbers.
            models.CheckConstraint(
                condition=(Q(operator=Operator.IS_TRUE) & Q(value__isnull=True))
                | (~Q(operator=Operator.IS_TRUE) & Q(value__isnull=False)),
                name="monitoring_graduationcriterion_value_iff_comparison",
            ),
            # Yes/no metrics use is_true; number metrics use a comparison.
            models.CheckConstraint(
                condition=(Q(metric__in=sorted(BOOLEAN_METRICS)) & Q(operator=Operator.IS_TRUE))
                | (Q(metric__in=sorted(NUMERIC_METRICS)) & ~Q(operator=Operator.IS_TRUE)),
                name="monitoring_graduationcriterion_operator_fits_metric",
            ),
            models.CheckConstraint(
                condition=Q(value__isnull=True) | Q(value__gte=0),
                name="monitoring_graduationcriterion_value_not_negative",
            ),
        ]

    def __str__(self) -> str:
        if self.operator == Operator.IS_TRUE:
            return f"{self.metric} is true"
        return f"{self.metric} {_OPERATOR_SYMBOLS.get(self.operator, self.operator)} {self.value}"

    def clean(self) -> None:
        """The database checks above, as messages next to the right field."""
        super().clean()
        if self.metric not in Metric.values or self.operator not in Operator.values:
            return  # field validation reports the invalid choice
        errors: FieldErrors = {}
        is_true = self.operator == Operator.IS_TRUE
        if Metric(self.metric) in BOOLEAN_METRICS and not is_true:
            errors["operator"] = [_("A yes/no metric must use 'is true'.")]
        elif Metric(self.metric) in NUMERIC_METRICS and is_true:
            errors["operator"] = [_("A number metric must use ≥, ≤ or =.")]
        if is_true and self.value is not None:
            errors["value"] = [_("Leave the value empty for 'is true'.")]
        elif not is_true and self.value is None:
            errors["value"] = [_("Give a value to compare with.")]
        if errors:
            raise ValidationError(errors)


# The mentor-visit checklist: fixed yes/no questions, defined in code (SPEC.md §6.4). Items and
# wording follow the wireframes (boards 08 and 14, ADR 0016).
CHECKLIST_LABELS: dict[str, Any] = {
    "business_open": _("Business open today"),
    "records_kept": _("Sales records kept"),
    "stock_adequate": _("Stock adequate"),
    "savings_this_week": _("Saved with BSG this week"),
    "separate_cash_box": _("Separate cash box"),
}
CHECKLIST_ITEMS: tuple[str, ...] = tuple(CHECKLIST_LABELS)


class VisitSource(models.TextChoices):
    """How a visit reached the system."""

    WEB = "web", _("web form")
    KOBO = "kobo", _("via Kobo")


class MentorVisit(BaseModel):
    """A field mentor's visit to a business. Recorded only by `services.record_mentor_visit`."""

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="mentor_visits",
        verbose_name=_("business"),
    )
    mentor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="mentor_visits",
        verbose_name=_("mentor"),
    )
    visited_on = models.DateField(_("visited on"))
    checklist = models.JSONField(_("checklist"))
    notes = models.TextField(_("notes"), blank=True)
    source = models.CharField(
        _("source"), max_length=10, choices=VisitSource.choices, default=VisitSource.WEB
    )

    class Meta:
        verbose_name = _("mentor visit")
        verbose_name_plural = _("mentor visits")
        ordering = ["-visited_on"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "visited_on"], name="monitoring_mentorvisit_one_per_day"
            ),
            models.CheckConstraint(
                condition=Q(source__in=VisitSource.values),
                name="monitoring_mentorvisit_source_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.business.code} {self.visited_on.isoformat()}"


class GraduationRecord(BaseModel):
    """A household's graduation: who triggered it, when, and the evidence (ADR 0012).

    Created only by `graduation.graduate_household`. `result` is a JSON snapshot of the
    evaluation at that moment, with money as strings.
    """

    household = models.OneToOneField(
        Household,
        on_delete=models.PROTECT,
        related_name="graduation_record",
        verbose_name=_("household"),
    )
    triggered_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="graduations_triggered",
        verbose_name=_("triggered by"),
    )
    graduated_at = models.DateTimeField(_("graduated at"))
    result = models.JSONField(_("result"))

    class Meta:
        verbose_name = _("graduation record")
        verbose_name_plural = _("graduation records")
        ordering = ["-graduated_at"]

    def __str__(self) -> str:
        return f"{self.household.code} graduated"


auditlog.register(OutcomeSurvey)
auditlog.register(GraduationCriterion)
# Visit notes are free text that may name a person, so the audit log records that they changed but
# never their value: anonymisation clears notes (ADR 0017) and could not reach a copy in the log.
auditlog.register(MentorVisit, mask_fields=["notes"], mask_callable="apps.core.audit.redact")
auditlog.register(GraduationRecord)
