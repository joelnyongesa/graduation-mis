"""Core models: abstract bases shared by every app, and the custom User."""

from __future__ import annotations

import functools
import uuid
from typing import Any, ClassVar
from zoneinfo import available_timezones

from auditlog.registry import auditlog
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from .schemas import validate_eligibility_questions


class TimeStampedModel(models.Model):
    """Adds created_at and updated_at to a model."""

    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        abstract = True


class BaseModel(TimeStampedModel):
    """Base for every model in this project: UUID primary key plus timestamps."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class UserManager(BaseUserManager["User"]):
    """Manager for a user model that logs in with email instead of a username."""

    use_in_migrations = True

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        """Trim and lowercase the whole address, so lookups and uniqueness ignore case."""
        return (email or "").strip().lower()

    def get_by_natural_key(self, username: str | None) -> User:
        """Find a user by email, ignoring case (used by the login backend)."""
        return self.get(email__iexact=self.normalize_email(username))

    def _create_user(self, email: str, password: str | None, **extra_fields: Any) -> User:
        email = self.normalize_email(email)
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields: Any) -> User:
        """Create a normal user. A missing password makes the account unusable for login."""
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields: Any
    ) -> User:
        """Create a system administrator (SPEC.md §7: not used in normal operation)."""
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("A superuser must have is_staff=True.")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("A superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """A person who signs in to the system. Email is the username.

    Programme roles come from ProgrammeMembership (Phase 2), not from this model.
    """

    email = models.EmailField(_("email address"), unique=True)
    full_name = models.CharField(_("full name"), max_length=150, blank=True)
    is_staff = models.BooleanField(
        _("staff status"),
        default=False,
        help_text=_("Can sign in to the Django admin."),
    )
    is_active = models.BooleanField(
        _("active"),
        default=True,
        help_text=_("Unselect this instead of deleting the account."),
    )

    objects: ClassVar[UserManager] = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        ordering = ["email"]
        constraints = [
            # `unique=True` alone is case-sensitive; this blocks "A@x.org" next to "a@x.org".
            models.UniqueConstraint(Lower("email"), name="core_user_email_ci_unique"),
        ]

    def __str__(self) -> str:
        return self.email

    def clean(self) -> None:
        super().clean()
        self.email = UserManager.normalize_email(self.email)


# Validation errors keyed by field name; messages may be lazy translation strings.
FieldErrors = dict[str, list[str | Promise]]

# Deepest geography supported, e.g. State > LGA > Ward > Community uses 4.
MAX_ADMIN_LEVELS = 6


@functools.cache
def _known_timezones() -> frozenset[str]:
    """IANA time zone names. Cached: scanning the tz database is slow."""
    return frozenset(available_timezones())


def empty_eligibility_questions() -> dict[str, Any]:
    """Default for Programme.eligibility_questions (a callable, so instances never share a dict)."""
    return {"questions": []}


class Programme(BaseModel):
    """One graduation programme in one country or region, with its own configuration.

    Kenya and Kaduna differ only through these fields (ADR 0003). Validated by `clean()`,
    which the admin runs on save; format rules are also database constraints.
    """

    name = models.CharField(_("name"), max_length=150)
    short_name = models.CharField(
        _("short name"),
        max_length=60,
        blank=True,
        help_text=_("Shown in menus, e.g. Kenya or Kaduna, Nigeria. Defaults to the name."),
    )
    code = models.CharField(
        _("code"), max_length=30, unique=True, help_text=_("Short unique code, e.g. KEN-GRAD.")
    )
    code_prefix = models.CharField(
        _("code prefix"),
        max_length=3,
        unique=True,
        help_text=_(
            "Three capital letters that start every household and participant code in this "
            "programme, e.g. KEN gives KEN-2026-000123. Unique across programmes (ADR 0009)."
        ),
    )
    country_code = models.CharField(
        _("country code"), max_length=2, help_text=_("ISO 3166-1 alpha-2, e.g. KE.")
    )
    currency = models.CharField(_("currency"), max_length=3, help_text=_("ISO 4217, e.g. KES."))
    timezone = models.CharField(
        _("time zone"), max_length=64, help_text=_("IANA time zone, e.g. Africa/Nairobi.")
    )
    admin_level_names = ArrayField(
        models.CharField(max_length=50),
        verbose_name=_("admin level names"),
        help_text=_(
            "Geography levels from the top down, separated by commas, "
            "e.g. County,Sub-county,Ward,Village."
        ),
    )
    eligibility_questions = models.JSONField(
        _("eligibility questions"),
        default=empty_eligibility_questions,
        help_text=_(
            "Targeting questions and their points. See docs/CONFIGURATION.md. "
            "Cannot be changed once the programme has households."
        ),
    )
    # Targeting and seed-capital plan, shown on the dashboard (wireframes 06 and 07, ADR 0016).
    eligibility_threshold = models.PositiveSmallIntegerField(
        _("eligibility threshold"),
        null=True,
        blank=True,
        help_text=_("Minimum eligibility score to enrol. Leave empty for no threshold."),
    )
    seed_capital_tranches = models.PositiveSmallIntegerField(
        _("seed capital tranches"),
        default=2,
        validators=[MinValueValidator(1)],
        help_text=_("How many tranches of seed capital each business receives."),
    )
    seed_capital_tranche_amount = models.DecimalField(
        _("amount per tranche"),
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_("Planned amount of each tranche, in the programme currency."),
    )
    is_active = models.BooleanField(_("active"), default=True)

    class Meta:
        verbose_name = _("programme")
        verbose_name_plural = _("programmes")
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(code_prefix__regex=r"^[A-Z]{3}$"),
                name="core_programme_code_prefix_format",
            ),
            models.CheckConstraint(
                condition=Q(country_code__regex=r"^[A-Z]{2}$"),
                name="core_programme_country_code_format",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"^[A-Z]{3}$"),
                name="core_programme_currency_format",
            ),
            models.CheckConstraint(
                condition=Q(admin_level_names__len__gte=1)
                & Q(admin_level_names__len__lte=MAX_ADMIN_LEVELS),
                name="core_programme_admin_levels_1_to_6",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"

    def clean(self) -> None:
        super().clean()
        errors: FieldErrors = {}
        if self.timezone not in _known_timezones():
            errors.setdefault("timezone", []).append(_("Unknown IANA time zone."))
        errors.update(self._level_name_errors())
        try:
            validate_eligibility_questions(self.eligibility_questions)
        except ValidationError as exc:
            errors.setdefault("eligibility_questions", []).extend(exc.messages)
        if not self._state.adding and not errors:
            errors.update(self._errors_from_existing_data())
        if errors:
            raise ValidationError(errors)

    def _level_name_errors(self) -> FieldErrors:
        names = self.admin_level_names or []
        if not 1 <= len(names) <= MAX_ADMIN_LEVELS:
            return {"admin_level_names": [_("Give between 1 and 6 levels.")]}
        if any(not n.strip() for n in names):
            return {"admin_level_names": [_("Level names cannot be blank.")]}
        if len({n.strip().lower() for n in names}) != len(names):
            return {"admin_level_names": [_("Level names must be different.")]}
        return {}

    def _errors_from_existing_data(self) -> FieldErrors:
        """Rules that protect data already recorded against this programme (ADR 0008)."""
        errors: FieldErrors = {}
        levels = len(self.admin_level_names or [])
        if self.admin_areas.filter(level__gte=levels).exists():
            errors["admin_level_names"] = [
                _("Areas exist at a level you are removing. Move or delete them first.")
            ]
        stored = Programme.objects.filter(pk=self.pk).values_list(
            "eligibility_questions", flat=True
        )
        if stored and stored[0] != self.eligibility_questions and self.households.exists():
            errors["eligibility_questions"] = [
                _("Households have already been scored with these questions.")
            ]
        return errors


class AdminArea(BaseModel):
    """A node in a programme's geography tree, e.g. a County, LGA, Ward or Village.

    `level` is 0 for the top level and indexes `programme.admin_level_names`.
    Rules that involve other rows (parent level, same programme, level within the
    programme's levels) are checked in `clean()`, not by the database (ADR 0008).
    """

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="admin_areas",
        verbose_name=_("programme"),
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name=_("parent"),
    )
    level = models.PositiveSmallIntegerField(_("level"), help_text=_("0 is the top level."))
    name = models.CharField(_("name"), max_length=100)
    code = models.CharField(
        _("code"), max_length=30, help_text=_("Unique within the programme, e.g. KE-047-02.")
    )

    class Meta:
        verbose_name = _("admin area")
        verbose_name_plural = _("admin areas")
        ordering = ["programme", "level", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["programme", "code"], name="core_adminarea_programme_code_unique"
            ),
            models.UniqueConstraint(
                fields=["parent", "name"], name="core_adminarea_sibling_name_unique"
            ),
            # NULLs never compare equal in a unique constraint, so top-level names need their own.
            models.UniqueConstraint(
                fields=["programme", "name"],
                condition=Q(parent__isnull=True),
                name="core_adminarea_top_level_name_unique",
            ),
            models.CheckConstraint(
                condition=Q(parent__isnull=True, level=0) | Q(parent__isnull=False, level__gt=0),
                name="core_adminarea_only_top_level_has_no_parent",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.level_name})"

    @property
    def level_name(self) -> str:
        """The programme's name for this level, e.g. "Ward"."""
        names = self.programme.admin_level_names
        return names[self.level] if self.level < len(names) else str(self.level)

    @property
    def is_lowest_level(self) -> bool:
        return self.level == len(self.programme.admin_level_names) - 1

    def clean(self) -> None:
        super().clean()
        if self.programme_id is None or self.level is None:
            return  # field validation reports the missing value
        errors: FieldErrors = {}
        if self.level >= len(self.programme.admin_level_names):
            errors["level"] = [_("The programme has no level this deep.")]
        if self.parent is None:
            if self.level != 0:
                errors["parent"] = [_("Only top-level areas can have no parent.")]
        else:
            if self.parent.programme_id != self.programme_id:
                errors["parent"] = [_("The parent belongs to another programme.")]
            elif self.level != self.parent.level + 1:
                errors["level"] = [_("The level must be one below the parent's level.")]
        if errors:
            raise ValidationError(errors)


class Role(models.TextChoices):
    """A user's role within one programme (SPEC.md §7)."""

    PROGRAMME_ADMIN = "programme_admin", _("Programme Admin")
    ME_OFFICER = "me_officer", _("M&E Officer")
    FIELD_MENTOR = "field_mentor", _("Field Mentor")
    GOVERNMENT_VIEWER = "government_viewer", _("Government Viewer")


class ProgrammeMembership(BaseModel):
    """Gives a user one role in one programme. Field Mentors are limited to `areas`.

    `areas` is many-to-many, so its rules cannot run in `clean()` (the links are saved after
    the row). They live in `core.services.validate_membership_areas`, used by the admin form
    and by `set_membership_areas`.
    """

    user = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="memberships", verbose_name=_("user")
    )
    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name=_("programme"),
    )
    role = models.CharField(_("role"), max_length=30, choices=Role.choices)
    areas = models.ManyToManyField(
        AdminArea,
        blank=True,
        related_name="memberships",
        verbose_name=_("areas"),
        help_text=_("Required for Field Mentors: they see only these areas and the areas below."),
    )

    class Meta:
        verbose_name = _("programme membership")
        verbose_name_plural = _("programme memberships")
        ordering = ["programme", "user"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "programme"], name="core_programmemembership_user_programme_unique"
            ),
            models.CheckConstraint(
                condition=Q(role__in=Role.values), name="core_programmemembership_role_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} — {self.get_role_display()} — {self.programme.code}"


class CodeEntity(models.TextChoices):
    """Record types that get a human-readable code from CodeSequence (ADR 0009)."""

    HOUSEHOLD = "household", _("Household")
    PARTICIPANT = "participant", _("Participant")
    BUSINESS = "business", _("Business")
    SAVINGS_GROUP = "savings_group", _("Savings group")


class CodeSequence(BaseModel):
    """The last number used for one record type, in one programme, in one year (ADR 0009).

    Incremented only by `core.services.next_code`, under a row lock.
    """

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="code_sequences",
        verbose_name=_("programme"),
    )
    entity = models.CharField(_("record type"), max_length=30, choices=CodeEntity.choices)
    year = models.PositiveSmallIntegerField(_("year"))
    last_value = models.PositiveIntegerField(_("last number used"), default=0)

    class Meta:
        verbose_name = _("code sequence")
        verbose_name_plural = _("code sequences")
        constraints = [
            models.UniqueConstraint(
                fields=["programme", "entity", "year"], name="core_codesequence_unique"
            ),
            models.CheckConstraint(
                condition=Q(entity__in=CodeEntity.values), name="core_codesequence_entity_valid"
            ),
            models.CheckConstraint(
                condition=Q(last_value__lte=999_999), name="core_codesequence_six_digits"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.programme.code_prefix} {self.entity} {self.year}: {self.last_value}"


# Audit every change (SPEC.md §6).
# - User: the password hash and login time are left out: the hash must not be copied into the
#   log, and last_login changes on every sign-in.
# - CodeSequence is not audited: it is a counter, and each increment is already implied by the
#   audited record that received the code (ADR 0009).
auditlog.register(User, exclude_fields=["password", "last_login"])
auditlog.register(Programme)
auditlog.register(AdminArea)
auditlog.register(ProgrammeMembership, m2m_fields={"areas"})
