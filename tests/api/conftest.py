"""Fixtures for API v1 tests: one programme with one record of every resource."""

import datetime as dt
from dataclasses import dataclass

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.api.models import ProgrammeAPIKey
from apps.core.models import Programme
from apps.livelihoods.models import Business, SavingsGroup
from apps.monitoring.models import CHECKLIST_ITEMS, GraduationRecord, MentorVisit
from apps.participants.models import Household, Participant
from tests.factories import ParticipantFactory, ParticipantIdentityFactory, UserFactory
from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsGroupFactory,
)
from tests.monitoring.factories import OutcomeSurveyFactory

# Every programme-scoped resource, by URL basename.
RESOURCES = [
    "area",
    "cohort",
    "household",
    "participant",
    "business",
    "savings-group",
    "disbursement",
    "mentor-visit",
    "survey",
    "graduation-result",
]

SECRET_NOTE = "Synthetic note naming somebody"


@dataclass
class World:
    programme: Programme
    household: Household
    participant: Participant
    business: Business
    group: SavingsGroup


def build_world(programme):
    """One record of every resource in `programme`."""
    participant = ParticipantFactory(household__programme=programme)
    household = participant.household
    ParticipantIdentityFactory(participant=participant)
    business = BusinessFactory(programme=programme)
    BusinessOwnerFactory(business=business, participant=participant)
    DisbursementFactory(business=business)
    group = SavingsGroupFactory(programme=programme, area=household.area)
    OutcomeSurveyFactory(household=household)
    MentorVisit.objects.create(
        business=business,
        mentor=UserFactory(),
        visited_on=dt.date(2026, 4, 1),
        checklist=dict.fromkeys(CHECKLIST_ITEMS, True),
        notes=SECRET_NOTE,
    )
    GraduationRecord.objects.create(
        household=household,
        triggered_by=UserFactory(),
        graduated_at=timezone.now(),
        result={"eligible": True, "criteria": []},
    )
    return World(programme, household, participant, business, group)


@pytest.fixture(autouse=True)
def _clear_throttle_counts():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def world(programme):
    return build_world(programme)


@pytest.fixture
def api():
    return APIClient()


def key_client(programme: Programme, **key_fields) -> APIClient:
    """A client authenticated with a fresh API key for `programme`."""
    _, key = ProgrammeAPIKey.objects.create_key(name="test", programme=programme, **key_fields)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Api-Key {key}")
    return client
