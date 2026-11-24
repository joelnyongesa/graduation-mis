"""Livelihoods domain: businesses, seed-capital disbursements and Business Savings Groups.

Rules that span rows or tables (owners in the programme, 1 to 3 owners, tranche numbering,
membership dates covering an entry) are checked in the services, not by the database (ADR 0008).
"""

from __future__ import annotations

from auditlog.registry import auditlog
from django.db import models
from django.db.models import F, Q
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, BaseModel, Programme, User
from apps.participants.models import Participant


class BusinessType(models.TextChoices):
    RETAIL = "retail", _("Retail")
    LIVESTOCK = "livestock", _("Livestock")
    AGRICULTURE = "agriculture", _("Agriculture")
    SERVICES = "services", _("Services")
    OTHER = "other", _("Other")


class BusinessStatus(models.TextChoices):
    ACTIVE = "active", _("Active")
    STRUGGLING = "struggling", _("Struggling")
    CLOSED = "closed", _("Closed")


class Business(BaseModel):
    """A micro-enterprise run by 1 to 3 participants. Created by `services.register_business`."""

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="businesses",
        verbose_name=_("programme"),
    )
    code = models.CharField(_("code"), max_length=20, unique=True, editable=False)
    name = models.CharField(_("name"), max_length=200)
    type = models.CharField(_("type"), max_length=20, choices=BusinessType.choices)
    start_date = models.DateField(_("start date"))
    status = models.CharField(
        _("status"), max_length=20, choices=BusinessStatus.choices, default=BusinessStatus.ACTIVE
    )
    status_changed_on = models.DateField(_("status changed on"), null=True, blank=True)
    owners = models.ManyToManyField(
        Participant,
        through="BusinessOwner",
        related_name="businesses",
        verbose_name=_("owners"),
    )

    class Meta:
        verbose_name = _("business")
        verbose_name_plural = _("businesses")
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=Q(type__in=BusinessType.values), name="livelihoods_business_type_valid"
            ),
            models.CheckConstraint(
                condition=Q(status__in=BusinessStatus.values),
                name="livelihoods_business_status_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.code


class BusinessOwner(BaseModel):
    """Links a participant to a business they own."""

    business = models.ForeignKey(
        Business, on_delete=models.PROTECT, related_name="ownerships", verbose_name=_("business")
    )
    participant = models.ForeignKey(
        Participant,
        on_delete=models.PROTECT,
        related_name="business_ownerships",
        verbose_name=_("participant"),
    )

    class Meta:
        verbose_name = _("business owner")
        verbose_name_plural = _("business owners")
        constraints = [
            models.UniqueConstraint(
                fields=["business", "participant"],
                name="livelihoods_businessowner_business_participant_unique",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.participant} owns {self.business}"


class Disbursement(BaseModel):
    """One tranche of seed capital recorded (not paid) against a business.

    Created only by `services.record_disbursement`, which numbers tranches 1, 2, … per business.
    """

    business = models.ForeignKey(
        Business,
        on_delete=models.PROTECT,
        related_name="disbursements",
        verbose_name=_("business"),
    )
    tranche_number = models.PositiveSmallIntegerField(_("tranche number"))
    amount = models.DecimalField(_("amount"), max_digits=14, decimal_places=2)
    disbursed_on = models.DateField(_("disbursed on"))
    recorded_by = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="disbursements_recorded",
        verbose_name=_("recorded by"),
    )

    class Meta:
        verbose_name = _("disbursement")
        verbose_name_plural = _("disbursements")
        ordering = ["business", "tranche_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["business", "tranche_number"],
                name="livelihoods_disbursement_business_tranche_unique",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="livelihoods_disbursement_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(tranche_number__gte=1), name="livelihoods_disbursement_tranche_min_1"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.business} tranche {self.tranche_number}"


class SavingsGroup(BaseModel):
    """A Business Savings Group (BSG). Created only by `services.form_savings_group`."""

    programme = models.ForeignKey(
        Programme,
        on_delete=models.PROTECT,
        related_name="savings_groups",
        verbose_name=_("programme"),
    )
    code = models.CharField(_("code"), max_length=20, unique=True, editable=False)
    name = models.CharField(_("name"), max_length=200)
    area = models.ForeignKey(
        AdminArea,
        on_delete=models.PROTECT,
        related_name="savings_groups",
        verbose_name=_("area"),
    )
    formed_on = models.DateField(_("formed on"))
    members = models.ManyToManyField(
        Participant,
        through="SavingsGroupMembership",
        related_name="savings_groups",
        verbose_name=_("members"),
    )

    class Meta:
        verbose_name = _("savings group")
        verbose_name_plural = _("savings groups")
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(
                fields=["programme", "name"], name="livelihoods_savingsgroup_programme_name_unique"
            ),
        ]

    def __str__(self) -> str:
        return self.code


class SavingsGroupMembership(BaseModel):
    """A participant's membership of a savings group. Open while `left_on` is empty.

    A participant may rejoin a group after leaving, so there can be several rows per pair, but
    at most one open one.
    """

    group = models.ForeignKey(
        SavingsGroup,
        on_delete=models.PROTECT,
        related_name="memberships",
        verbose_name=_("savings group"),
    )
    participant = models.ForeignKey(
        Participant,
        on_delete=models.PROTECT,
        related_name="savings_group_memberships",
        verbose_name=_("participant"),
    )
    joined_on = models.DateField(_("joined on"))
    left_on = models.DateField(_("left on"), null=True, blank=True)

    class Meta:
        verbose_name = _("savings group membership")
        verbose_name_plural = _("savings group memberships")
        ordering = ["group", "joined_on"]
        constraints = [
            models.CheckConstraint(
                condition=Q(left_on__isnull=True) | Q(left_on__gte=F("joined_on")),
                name="livelihoods_membership_left_after_joined",
            ),
            models.UniqueConstraint(
                fields=["group", "participant"],
                condition=Q(left_on__isnull=True),
                name="livelihoods_membership_one_open_per_participant",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.participant} in {self.group}"


class SavingsEntryType(models.TextChoices):
    SAVING = "saving", _("Saving")
    LOAN_ISSUED = "loan_issued", _("Loan issued")
    LOAN_REPAID = "loan_repaid", _("Loan repaid")


class SavingsEntry(BaseModel):
    """One saving, loan or repayment by a member. Created by `services.record_savings_entry`."""

    group = models.ForeignKey(
        SavingsGroup,
        on_delete=models.PROTECT,
        related_name="entries",
        verbose_name=_("savings group"),
    )
    member = models.ForeignKey(
        Participant,
        on_delete=models.PROTECT,
        related_name="savings_entries",
        verbose_name=_("member"),
    )
    entry_type = models.CharField(_("entry type"), max_length=20, choices=SavingsEntryType.choices)
    amount = models.DecimalField(_("amount"), max_digits=14, decimal_places=2)
    entry_date = models.DateField(_("entry date"))

    class Meta:
        verbose_name = _("savings entry")
        verbose_name_plural = _("savings entries")
        ordering = ["group", "entry_date"]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="livelihoods_savingsentry_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(entry_type__in=SavingsEntryType.values),
                name="livelihoods_savingsentry_type_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_entry_type_display()} {self.amount} by {self.member} in {self.group}"


# Audit every change (SPEC.md §6). No personal fields live here: owners and members are
# referenced by participant, whose names are masked in the participants app's registration.
auditlog.register(Business)
auditlog.register(BusinessOwner)
auditlog.register(Disbursement)
auditlog.register(SavingsGroup)
auditlog.register(SavingsGroupMembership)
auditlog.register(SavingsEntry)
