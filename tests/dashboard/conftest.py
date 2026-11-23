"""A programme with two areas (A and B), records in each, and one user per role.

The Field Mentor covers area A only, so every scoping test checks that B's records stay hidden.
"""

from dataclasses import dataclass

import pytest
from django.test import Client

from apps.core.models import Programme, Role, User
from apps.core.services import set_membership_areas
from apps.livelihoods.models import Business, SavingsGroup
from apps.participants.models import Household, Participant
from tests.factories import (
    AdminAreaFactory,
    HouseholdFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeMembershipFactory,
)
from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsGroupFactory,
)

NATIONAL_ID = "12345678"


@dataclass
class Side:
    household: Household
    participant: Participant
    business: Business
    group: SavingsGroup


@dataclass
class World:
    programme: Programme
    a: Side
    b: Side
    users: dict[Role, User]

    def client(self, role):
        client = Client()
        client.force_login(self.users[role])
        return client


def build_side(programme, national_id):
    area = AdminAreaFactory.lowest_level_in(programme)
    household = HouseholdFactory(programme=programme, area=area)
    participant = ParticipantFactory(household=household)
    ParticipantIdentityFactory(participant=participant, national_id=national_id)
    business = BusinessFactory(programme=programme)
    BusinessOwnerFactory(business=business, participant=participant)
    DisbursementFactory(business=business)
    group = SavingsGroupFactory(programme=programme, area=area)
    return Side(household, participant, business, group)


def build_world(programme):
    a = build_side(programme, NATIONAL_ID)
    b = build_side(programme, "87654321")
    users = {}
    for role in Role:
        membership = ProgrammeMembershipFactory(programme=programme, role=role)
        if role == Role.FIELD_MENTOR:
            set_membership_areas(membership, [a.household.area])
        users[role] = membership.user
    return World(programme, a, b, users)


@pytest.fixture
def world(programme):
    return build_world(programme)
