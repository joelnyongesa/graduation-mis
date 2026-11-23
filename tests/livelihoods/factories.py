"""factory_boy factories for the livelihoods app. Synthetic data only.

They bypass the services: use them for test setup, and the services for behaviour under test.
"""

import datetime as dt
from decimal import Decimal

from factory.declarations import LazyAttribute, Sequence, SubFactory
from factory.django import DjangoModelFactory

from apps.livelihoods.models import (
    Business,
    BusinessOwner,
    BusinessType,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroup,
    SavingsGroupMembership,
)
from tests.factories import (
    AdminAreaFactory,
    ParticipantFactory,
    ProgrammeFactory,
    UserFactory,
)


class BusinessFactory(DjangoModelFactory[Business]):
    class Meta:
        model = Business

    programme = SubFactory(ProgrammeFactory)
    code = Sequence(lambda n: f"BUS-2026-{n:06d}")
    name = Sequence(lambda n: f"Business {n}")
    type = BusinessType.RETAIL
    start_date = dt.date(2026, 2, 1)


class BusinessOwnerFactory(DjangoModelFactory[BusinessOwner]):
    class Meta:
        model = BusinessOwner

    business = SubFactory(BusinessFactory)
    participant = LazyAttribute(
        lambda o: ParticipantFactory(household__programme=o.business.programme)
    )


class DisbursementFactory(DjangoModelFactory[Disbursement]):
    class Meta:
        model = Disbursement

    business = SubFactory(BusinessFactory)
    tranche_number = 1
    amount = Decimal("15000.00")
    disbursed_on = dt.date(2026, 3, 1)
    recorded_by = SubFactory(UserFactory)


class SavingsGroupFactory(DjangoModelFactory[SavingsGroup]):
    class Meta:
        model = SavingsGroup

    programme = SubFactory(ProgrammeFactory)
    code = Sequence(lambda n: f"BSG-2026-{n:06d}")
    name = Sequence(lambda n: f"Savings group {n}")
    area = LazyAttribute(lambda o: AdminAreaFactory(programme=o.programme))
    formed_on = dt.date(2026, 2, 1)


class SavingsGroupMembershipFactory(DjangoModelFactory[SavingsGroupMembership]):
    class Meta:
        model = SavingsGroupMembership

    group = SubFactory(SavingsGroupFactory)
    participant = LazyAttribute(
        lambda o: ParticipantFactory(household__programme=o.group.programme)
    )
    joined_on = dt.date(2026, 2, 1)
    left_on = None


class SavingsEntryFactory(DjangoModelFactory[SavingsEntry]):
    class Meta:
        model = SavingsEntry

    group = SubFactory(SavingsGroupFactory)
    member = LazyAttribute(lambda o: ParticipantFactory(household__programme=o.group.programme))
    entry_type = SavingsEntryType.SAVING
    amount = Decimal("200.00")
    entry_date = dt.date(2026, 3, 1)
