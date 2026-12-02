"""One record of every exported entity, with recognisable personal data to search the files for."""

import datetime as dt
from dataclasses import dataclass

import pyarrow.parquet as pq
import pytest

from apps.livelihoods.models import Business
from apps.monitoring.models import CHECKLIST_ITEMS, GraduationRecord, MentorVisit
from apps.participants.models import Participant, ParticipantIdentity
from tests.factories import (
    ConsentRecordFactory,
    ParticipantFactory,
    ParticipantIdentityFactory,
    UserFactory,
)
from tests.livelihoods.factories import (
    BusinessFactory,
    BusinessOwnerFactory,
    DisbursementFactory,
    SavingsEntryFactory,
    SavingsGroupMembershipFactory,
)
from tests.monitoring.factories import OutcomeSurveyFactory

SECRET = "test-only-pseudonym-secret-0123456789"
VISIT_NOTES = "Spoke with Zawadi Kiprotich about stock"
BUSINESS_NAME = "Zawadi Kiprotich General Shop"
SHARED_CODE = "KEN-2026-000042"


@dataclass
class World:
    participant: Participant
    identity: ParticipantIdentity
    business: Business


@pytest.fixture
def world(programme):
    """Runs once per demo programme (Kenya, Kaduna), via the shared `programme` fixture."""
    participant = ParticipantFactory(
        household__programme=programme,
        # As in real data, household, business and group codes can equal the participant's code.
        household__code=SHARED_CODE,
        code=SHARED_CODE,
        first_name="Zawadi",
        last_name="Kiprotich",
    )
    identity = ParticipantIdentityFactory(
        participant=participant, national_id="98765432", phone_number="+254799111222"
    )
    mentor = UserFactory(full_name="Mentor Person")
    ConsentRecordFactory(participant=participant, obtained_by=mentor)
    business = BusinessFactory(programme=programme, name=BUSINESS_NAME, code=SHARED_CODE)
    BusinessOwnerFactory(business=business, participant=participant)
    DisbursementFactory(business=business, recorded_by=mentor)
    membership = SavingsGroupMembershipFactory(
        group__programme=programme, group__code=SHARED_CODE, participant=participant
    )
    SavingsEntryFactory(group=membership.group, member=participant)
    OutcomeSurveyFactory(household=participant.household)
    MentorVisit.objects.create(
        business=business,
        mentor=mentor,
        visited_on=dt.date(2026, 3, 2),
        checklist=dict.fromkeys(CHECKLIST_ITEMS, True),
        notes=VISIT_NOTES,
    )
    GraduationRecord.objects.create(
        household=participant.household,
        triggered_by=mentor,
        graduated_at=dt.datetime(2026, 11, 1, 9, tzinfo=dt.UTC),
        result={"graduated": True, "criteria": []},
    )
    return World(participant, identity, business)


def read(tmp_path, entity, day):
    """The exported table for `entity` and `day` from a file:// export under `tmp_path`."""
    return pq.read_table(tmp_path / entity / f"dt={day.isoformat()}" / "part-000.parquet")
