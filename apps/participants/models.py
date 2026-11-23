"""Participants domain: cohorts, households, participants, identity and consent.

Rules that span rows or tables (area level, same programme, answers matching the programme's
questions) are checked in `clean()` and in the services, not by the database (ADR 0008).
"""

from __future__ import annotations

from auditlog.registry import auditlog
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, BaseModel, FieldErrors, Programme, User
from apps.core.schemas import validate_eligibility_answers

# E.164 shape: a plus sign, a country code that does not start with 0, then 7 to 14 more digits.
PHONE_PATTERN = r"^\+[1-9][0-9]{7,14}$"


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


class Sex(models.TextChoices):
    FEMALE = "female", _("Female")
    MALE = "male", _("Male")
    OTHER = "other", _("Other")


class ParticipantStatus(models.TextChoices):
    ENROLLED = "enrolled", _("Enrolled")
    ACTIVE = "active", _("Active")
    GRADUATED = "graduated", _("Graduated")
    EXITED = "exited", _("Exited")


class ExitReason(models.TextChoices):
    CONSENT_WITHDRAWN = "consent_withdrawn", _("Consent withdrawn")
    MOVED_AWAY = "moved_away", _("Moved away")
    DECEASED = "deceased", _("Deceased")
    VOLUNTARY = "voluntary", _("Left voluntarily")
    OTHER = "other", _("Other")


class Participant(BaseModel):
    """The enrolled person. Created only by `services.enrol_participant`, with consent.

    Identity data (national ID, phone) lives in ParticipantIdentity so it can be restricted,
    excluded from exports and deleted on anonymisation (SPEC.md §6.2, §8).
    """

    household = models.ForeignKey(
        Household,
        on_delete=models.PROTECT,
        related_name="participants",
        verbose_name=_("household"),
    )
    cohort = models.ForeignKey(
        Cohort, on_delete=models.PROTECT, related_name="participants", verbose_name=_("cohort")
    )
    code = models.CharField(_("code"), max_length=20, unique=True, editable=False)
    first_name = models.CharField(_("first name"), max_length=100)
    last_name = models.CharField(_("last name"), max_length=100)
    sex = models.CharField(_("sex"), max_length=10, choices=Sex.choices)
    year_of_birth = models.PositiveSmallIntegerField(_("year of birth"))
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=ParticipantStatus.choices,
        default=ParticipantStatus.ENROLLED,
    )
    exit_reason = models.CharField(
        _("exit reason"),
        max_length=30,
        choices=ExitReason.choices,
        blank=True,
        help_text=_("Required when the status is Exited; empty otherwise."),
    )
    anonymised_at = models.DateTimeField(_("anonymised at"), null=True, blank=True)

    class Meta:
        verbose_name = _("participant")
        verbose_name_plural = _("participants")
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(sex__in=Sex.values), name="participants_participant_sex_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=ParticipantStatus.values),
                name="participants_participant_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(exit_reason="") | Q(exit_reason__in=ExitReason.values),
                name="participants_participant_exit_reason_valid",
            ),
            # A database check cannot use the current year (it is not immutable); the service
            # checks that the year is not in the future.
            models.CheckConstraint(
                condition=Q(year_of_birth__gte=1900, year_of_birth__lte=2100),
                name="participants_participant_year_of_birth_range",
            ),
            # Exited if and only if there is an exit reason.
            models.CheckConstraint(
                condition=(Q(status=ParticipantStatus.EXITED) & ~Q(exit_reason=""))
                | (~Q(status=ParticipantStatus.EXITED) & Q(exit_reason="")),
                name="participants_participant_exit_reason_iff_exited",
            ),
            models.CheckConstraint(
                condition=Q(anonymised_at__isnull=True) | Q(status=ParticipantStatus.EXITED),
                name="participants_participant_anonymised_only_if_exited",
            ),
        ]

    def __str__(self) -> str:
        # The code, not the name: str() ends up in logs, audit entries and admin breadcrumbs.
        return self.code


class ParticipantIdentity(BaseModel):
    """Sensitive identifiers, kept apart from Participant (SPEC.md §6.2, §8).

    Anonymisation deletes this row and keeps the participant, so this is the only foreign key
    that cascades.
    """

    participant = models.OneToOneField(
        Participant,
        on_delete=models.CASCADE,
        related_name="identity",
        verbose_name=_("participant"),
    )
    national_id = models.CharField(_("national ID"), max_length=32, blank=True)
    phone_number = models.CharField(
        _("phone number"),
        max_length=16,
        blank=True,
        validators=[
            RegexValidator(PHONE_PATTERN, _("Use international format, e.g. +254700000000."))
        ],
    )

    class Meta:
        verbose_name = _("participant identity")
        verbose_name_plural = _("participant identities")
        constraints = [
            models.CheckConstraint(
                condition=Q(phone_number="") | Q(phone_number__regex=PHONE_PATTERN),
                name="participants_identity_phone_e164",
            ),
        ]

    def __str__(self) -> str:
        return f"Identity of {self.participant}"


class ConsentMethod(models.TextChoices):
    VERBAL_RECORDED = "verbal_recorded", _("Verbal (recorded)")
    SIGNED = "signed", _("Signed")
    THUMBPRINT = "thumbprint", _("Thumbprint")


class ConsentRecord(BaseModel):
    """Recorded informed consent. A participant has at most one consent that is not withdrawn."""

    participant = models.ForeignKey(
        Participant,
        on_delete=models.PROTECT,
        related_name="consent_records",
        verbose_name=_("participant"),
    )
    consent_version = models.CharField(_("consent version"), max_length=20)
    obtained_at = models.DateTimeField(_("obtained at"))
    obtained_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="consents_obtained",
        verbose_name=_("obtained by"),
    )
    method = models.CharField(_("method"), max_length=20, choices=ConsentMethod.choices)
    withdrawn_at = models.DateTimeField(_("withdrawn at"), null=True, blank=True)

    class Meta:
        verbose_name = _("consent record")
        verbose_name_plural = _("consent records")
        ordering = ["participant", "-obtained_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(method__in=ConsentMethod.values),
                name="participants_consent_method_valid",
            ),
            models.CheckConstraint(
                condition=~Q(consent_version=""), name="participants_consent_version_not_blank"
            ),
            models.CheckConstraint(
                condition=Q(withdrawn_at__isnull=True) | Q(withdrawn_at__gte=F("obtained_at")),
                name="participants_consent_withdrawn_after_obtained",
            ),
            models.UniqueConstraint(
                fields=["participant"],
                condition=Q(withdrawn_at__isnull=True),
                name="participants_consent_one_active_per_participant",
            ),
        ]

    def __str__(self) -> str:
        return f"Consent {self.consent_version} for {self.participant}"


auditlog.register(Cohort)
auditlog.register(Household)
# Personal values are masked in the audit log: anonymisation (SPEC.md §8.7) could not remove
# them from there. The log still records who changed which field, and when.
_REDACT = "apps.core.audit.redact"
auditlog.register(Participant, mask_fields=["first_name", "last_name"], mask_callable=_REDACT)
auditlog.register(
    ParticipantIdentity, mask_fields=["national_id", "phone_number"], mask_callable=_REDACT
)
auditlog.register(ConsentRecord)
