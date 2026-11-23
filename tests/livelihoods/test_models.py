"""Livelihoods models: each database constraint rejects bad data (SPEC.md §6.3, §11.1)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction

from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsEntryFactory,
    SavingsGroupFactory,
    SavingsGroupMembershipFactory,
)

pytestmark = pytest.mark.django_db


def rejected_by_database(factory, **fields):
    with pytest.raises(IntegrityError), transaction.atomic():
        factory(**fields)


# --- Business


def test_business_code_must_be_unique():
    BusinessFactory(code="KEN-2026-000001")
    rejected_by_database(BusinessFactory, code="KEN-2026-000001")


def test_business_type_must_be_a_known_choice():
    rejected_by_database(BusinessFactory, type="mining")


def test_business_status_must_be_a_known_choice():
    rejected_by_database(BusinessFactory, status="dormant")


def test_participant_cannot_own_the_same_business_twice():
    ownership = BusinessOwnerFactory()
    rejected_by_database(
        BusinessOwnerFactory, business=ownership.business, participant=ownership.participant
    )


# --- Disbursement


def test_tranche_number_is_unique_per_business():
    disbursement = DisbursementFactory(tranche_number=1)
    rejected_by_database(DisbursementFactory, business=disbursement.business, tranche_number=1)


def test_same_tranche_number_is_allowed_on_different_businesses():
    DisbursementFactory(tranche_number=1)
    DisbursementFactory(tranche_number=1)


@pytest.mark.parametrize("amount", [Decimal("0.00"), Decimal("-1.00")])
def test_disbursement_amount_must_be_positive(amount):
    rejected_by_database(DisbursementFactory, amount=amount)


def test_tranche_number_starts_at_one():
    rejected_by_database(DisbursementFactory, tranche_number=0)


# --- SavingsGroup


def test_savings_group_code_must_be_unique():
    SavingsGroupFactory(code="KEN-2026-000001")
    rejected_by_database(SavingsGroupFactory, code="KEN-2026-000001")


def test_savings_group_names_are_unique_within_a_programme():
    group = SavingsGroupFactory(name="Umoja")
    rejected_by_database(SavingsGroupFactory, programme=group.programme, name="Umoja")


def test_savings_group_names_may_repeat_across_programmes():
    SavingsGroupFactory(name="Umoja")
    SavingsGroupFactory(name="Umoja")


# --- SavingsGroupMembership


def test_member_cannot_leave_before_joining():
    rejected_by_database(
        SavingsGroupMembershipFactory,
        joined_on=dt.date(2026, 3, 1),
        left_on=dt.date(2026, 2, 28),
    )


def test_member_can_leave_on_the_day_they_joined():
    SavingsGroupMembershipFactory(joined_on=dt.date(2026, 3, 1), left_on=dt.date(2026, 3, 1))


def test_participant_has_at_most_one_open_membership_per_group():
    membership = SavingsGroupMembershipFactory()
    rejected_by_database(
        SavingsGroupMembershipFactory,
        group=membership.group,
        participant=membership.participant,
    )


def test_participant_can_rejoin_a_group_after_leaving():
    old = SavingsGroupMembershipFactory(left_on=dt.date(2026, 4, 1))
    SavingsGroupMembershipFactory(
        group=old.group, participant=old.participant, joined_on=dt.date(2026, 5, 1)
    )


# --- SavingsEntry


@pytest.mark.parametrize("amount", [Decimal("0.00"), Decimal("-5.00")])
def test_savings_entry_amount_must_be_positive(amount):
    rejected_by_database(SavingsEntryFactory, amount=amount)


def test_savings_entry_type_must_be_a_known_choice():
    rejected_by_database(SavingsEntryFactory, entry_type="gift")
