"""Write operations for businesses, disbursements and savings groups.

Cross-row rules are checked here, not by the database (ADR 0008). Log only codes and UUIDs,
never names (SPEC.md §8.3).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _

from apps.core.models import AdminArea, CodeEntity, FieldErrors, Programme, User
from apps.core.services import next_code
from apps.participants.models import Participant, ParticipantStatus

from .models import (
    Business,
    BusinessOwner,
    BusinessStatus,
    BusinessType,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroup,
    SavingsGroupMembership,
)

logger = logging.getLogger(__name__)

MIN_OWNERS = 1
MAX_OWNERS = 3


def _today(programme: Programme) -> date:
    """Today's date in the programme's time zone."""
    return timezone.localdate(timezone=ZoneInfo(programme.timezone))


def _owner_errors(programme: Programme, owners: Sequence[Participant]) -> FieldErrors:
    if not MIN_OWNERS <= len(owners) <= MAX_OWNERS:
        return {"owners": [_("A business has between 1 and 3 owners.")]}
    if len({owner.pk for owner in owners}) != len(owners):
        return {"owners": [_("The same participant is listed as an owner twice.")]}
    messages: list[str | Promise] = []
    if any(owner.household.programme_id != programme.pk for owner in owners):
        messages.append(_("Every owner must be a participant in this programme."))
    if any(owner.status == ParticipantStatus.EXITED for owner in owners):
        messages.append(_("A participant who has exited cannot own a business."))
    return {"owners": messages} if messages else {}


@transaction.atomic
def register_business(
    *,
    programme: Programme,
    name: str,
    type: BusinessType,
    start_date: date,
    owners: Sequence[Participant],
) -> Business:
    """Create a business with a new code and its owners.

    Rules: 1 to 3 different owners, all participants of `programme` who have not exited.
    """
    errors = _owner_errors(programme, owners)
    if errors:
        raise ValidationError(errors)
    business = Business(programme=programme, name=name, type=type, start_date=start_date)
    business.full_clean(exclude=["code"])  # the code is assigned only once data is valid
    business.code = next_code(programme=programme, entity=CodeEntity.BUSINESS)
    business.save()
    for owner in owners:
        BusinessOwner.objects.create(business=business, participant=owner)
    logger.info(
        "Registered business %s (%s) with owners %s",
        business.code,
        business.pk,
        ", ".join(owner.code for owner in owners),
    )
    return business


def set_business_status(business: Business, status: BusinessStatus) -> Business:
    """Change a business's status (active, struggling or closed) and record the date it changed."""
    if business.status != status:
        business.status_changed_on = timezone.localdate(
            timezone=ZoneInfo(business.programme.timezone)
        )
    business.status = status
    business.full_clean()
    business.save(update_fields=["status", "status_changed_on", "updated_at"])
    logger.info("Business %s status set to %s", business.code, business.status)
    return business


@transaction.atomic
def record_disbursement(
    *, business: Business, amount: Decimal, disbursed_on: date, recorded_by: User
) -> Disbursement:
    """Record the next tranche of seed capital for a business (recorded, never paid out).

    Locks the business so concurrent calls get consecutive tranche numbers. Rules: the business
    is not closed; the amount is positive; the date is not in the future (programme time zone)
    or before the business started; the recorder is a member of the programme.
    """
    business = Business.objects.select_for_update().select_related("programme").get(pk=business.pk)
    programme = business.programme
    errors: FieldErrors = {}
    if business.status == BusinessStatus.CLOSED:
        errors["business"] = [_("A closed business cannot receive disbursements.")]
    if amount <= 0:
        errors["amount"] = [_("The amount must be greater than zero.")]
    if disbursed_on > _today(programme):
        errors.setdefault("disbursed_on", []).append(_("The date cannot be in the future."))
    if disbursed_on < business.start_date:
        errors.setdefault("disbursed_on", []).append(
            _("The date cannot be before the business started.")
        )
    if not recorded_by.memberships.filter(programme=programme).exists():
        errors["recorded_by"] = [_("Disbursements must be recorded by a member of the programme.")]
    if errors:
        raise ValidationError(errors)

    last = business.disbursements.aggregate(last=Max("tranche_number"))["last"] or 0
    disbursement = Disbursement(
        business=business,
        tranche_number=last + 1,
        amount=amount,
        disbursed_on=disbursed_on,
        recorded_by=recorded_by,
    )
    disbursement.full_clean()
    disbursement.save()
    logger.info(
        "Recorded disbursement %s tranche %s for business %s",
        disbursement.pk,
        disbursement.tranche_number,
        business.code,
    )
    return disbursement


@transaction.atomic
def form_savings_group(
    *, programme: Programme, name: str, area: AdminArea, formed_on: date
) -> SavingsGroup:
    """Create a savings group with a new code.

    Rules: the area belongs to the programme; the formation date is not in the future.
    """
    errors: FieldErrors = {}
    if area.programme_id != programme.pk:
        errors["area"] = [_("The area belongs to another programme.")]
    if formed_on > _today(programme):
        errors["formed_on"] = [_("The date cannot be in the future.")]
    if errors:
        raise ValidationError(errors)
    group = SavingsGroup(programme=programme, name=name, area=area, formed_on=formed_on)
    group.full_clean(exclude=["code"])  # also checks the name is unique in the programme
    group.code = next_code(programme=programme, entity=CodeEntity.SAVINGS_GROUP)
    group.save()
    logger.info("Formed savings group %s (%s)", group.code, group.pk)
    return group


@transaction.atomic
def add_savings_group_member(
    *, group: SavingsGroup, participant: Participant, joined_on: date
) -> SavingsGroupMembership:
    """Open a membership of a savings group for a participant.

    Rules: the participant is in the group's programme and has not exited; they have no open
    membership of this group; they join on or after the group was formed and not in the future.
    """
    errors: FieldErrors = {}
    if participant.household.programme_id != group.programme_id:
        errors["participant"] = [_("The participant belongs to another programme.")]
    elif participant.status == ParticipantStatus.EXITED:
        errors["participant"] = [_("A participant who has exited cannot join a savings group.")]
    elif group.memberships.filter(participant=participant, left_on__isnull=True).exists():
        errors["participant"] = [_("The participant is already a member of this group.")]
    if joined_on < group.formed_on:
        errors.setdefault("joined_on", []).append(
            _("A member cannot join before the group was formed.")
        )
    if joined_on > _today(group.programme):
        errors.setdefault("joined_on", []).append(_("The date cannot be in the future."))
    if errors:
        raise ValidationError(errors)
    membership = SavingsGroupMembership(group=group, participant=participant, joined_on=joined_on)
    membership.full_clean()
    membership.save()
    logger.info("Participant %s joined savings group %s", participant.code, group.code)
    return membership


def leave_savings_group(
    membership: SavingsGroupMembership, *, left_on: date
) -> SavingsGroupMembership:
    """Close an open membership. Rules: not already left; `left_on` is not before `joined_on`."""
    if membership.left_on is not None:
        raise ValidationError({"left_on": [_("This member has already left the group.")]})
    if left_on < membership.joined_on:
        raise ValidationError(
            {"left_on": [_("A member cannot leave before the date they joined.")]}
        )
    membership.left_on = left_on
    membership.full_clean()
    membership.save(update_fields=["left_on", "updated_at"])
    logger.info(
        "Participant %s left savings group %s",
        membership.participant.code,
        membership.group.code,
    )
    return membership


def record_savings_entry(
    *,
    group: SavingsGroup,
    member: Participant,
    entry_type: SavingsEntryType,
    amount: Decimal,
    entry_date: date,
) -> SavingsEntry:
    """Record a saving, loan or repayment by a group member.

    Rules: the member belonged to the group on `entry_date`; the amount is positive; the date is
    not in the future (programme time zone).
    """
    errors: FieldErrors = {}
    member_on_date = (
        group.memberships.filter(participant=member, joined_on__lte=entry_date)
        .exclude(left_on__lt=entry_date)
        .exists()
    )
    if not member_on_date:
        errors["member"] = [_("The participant was not a member of this group on that date.")]
    if amount <= 0:
        errors["amount"] = [_("The amount must be greater than zero.")]
    if entry_date > _today(group.programme):
        errors["entry_date"] = [_("The date cannot be in the future.")]
    if errors:
        raise ValidationError(errors)
    entry = SavingsEntry(
        group=group, member=member, entry_type=entry_type, amount=amount, entry_date=entry_date
    )
    entry.full_clean()
    entry.save()
    logger.info(
        "Recorded savings entry %s (%s) for %s in group %s",
        entry.pk,
        entry.entry_type,
        member.code,
        group.code,
    )
    return entry
