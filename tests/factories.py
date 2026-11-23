"""factory_boy factories. One per model (SPEC.md §11). Synthetic data only."""

import copy
import datetime as dt

from factory.declarations import LazyAttribute, LazyFunction, Sequence, SubFactory
from factory.django import DjangoModelFactory, Password
from factory.faker import Faker

from apps.core.demo_data import KENYA
from apps.core.models import AdminArea, Programme, ProgrammeMembership, Role, User
from apps.participants.models import (
    Cohort,
    ConsentMethod,
    ConsentRecord,
    Household,
    Participant,
    ParticipantIdentity,
    Sex,
)
from apps.participants.services import compute_eligibility_score

DEFAULT_TEST_PASSWORD = "test-password-123"


def _letters(n: int) -> str:
    """Three capital letters, different for each n (AAA, AAB, …), for unique code prefixes."""
    return "".join(chr(65 + (n // 26**i) % 26) for i in (2, 1, 0))


class UserFactory(DjangoModelFactory[User]):
    class Meta:
        model = User
        skip_postgeneration_save = True

    # example.org is reserved for documentation, so these never reach a real mailbox.
    email = Sequence(lambda n: f"user{n}@example.org")
    full_name = Faker("name")
    password = Password(DEFAULT_TEST_PASSWORD)


class ProgrammeFactory(DjangoModelFactory[Programme]):
    """A Kenya-shaped programme with unique codes. Pass demo_data.KADUNA fields for Kaduna."""

    class Meta:
        model = Programme

    name = Sequence(lambda n: f"Test programme {n}")
    code = Sequence(lambda n: f"TST-{n}")
    code_prefix = Sequence(_letters)
    country_code = KENYA["country_code"]
    currency = KENYA["currency"]
    timezone = KENYA["timezone"]
    admin_level_names = LazyFunction(lambda: list(KENYA["admin_level_names"]))
    eligibility_questions = LazyFunction(lambda: copy.deepcopy(KENYA["eligibility_questions"]))


class AdminAreaFactory(DjangoModelFactory[AdminArea]):
    """A top-level area. Use `child_of(parent)` for lower levels."""

    class Meta:
        model = AdminArea

    programme = SubFactory(ProgrammeFactory)
    parent = None
    level = 0
    name = Sequence(lambda n: f"Area {n}")
    code = Sequence(lambda n: f"A-{n:05d}")

    @classmethod
    def child_of(cls, parent: AdminArea, **kwargs) -> AdminArea:
        return cls.create(
            programme=parent.programme, parent=parent, level=parent.level + 1, **kwargs
        )

    @classmethod
    def lowest_level_in(cls, programme: Programme) -> AdminArea:
        """A chain of areas from the top down to the programme's lowest level; returns the last."""
        area = cls.create(programme=programme)
        for _ in programme.admin_level_names[1:]:
            area = cls.child_of(area)
        return area


class ProgrammeMembershipFactory(DjangoModelFactory[ProgrammeMembership]):
    """A membership without areas. For Field Mentors call services.set_membership_areas after."""

    class Meta:
        model = ProgrammeMembership

    user = SubFactory(UserFactory)
    programme = SubFactory(ProgrammeFactory)
    role = Role.ME_OFFICER


class CohortFactory(DjangoModelFactory[Cohort]):
    class Meta:
        model = Cohort

    programme = SubFactory(ProgrammeFactory)
    name = Sequence(lambda n: f"Cohort {n}")
    start_date = dt.date(2026, 1, 1)
    end_date = dt.date(2027, 12, 31)


def default_answers(programme: Programme) -> dict[str, object]:
    """Valid answers to a programme's questions: true for booleans, the first option otherwise."""
    return {
        q["key"]: True if q["type"] == "boolean" else q["options"][0]["value"]
        for q in programme.eligibility_questions["questions"]
    }


class HouseholdFactory(DjangoModelFactory[Household]):
    """A valid household in a lowest-level area. Bypasses the service: use it for test setup."""

    class Meta:
        model = Household

    programme = SubFactory(ProgrammeFactory)
    code = Sequence(lambda n: f"TST-2026-{n:06d}")
    area = LazyAttribute(lambda o: AdminAreaFactory.lowest_level_in(o.programme))
    size = 4
    eligibility_answers = LazyAttribute(lambda o: default_answers(o.programme))
    eligibility_score = LazyAttribute(
        lambda o: compute_eligibility_score(
            o.programme.eligibility_questions, o.eligibility_answers
        )
    )


class ParticipantFactory(DjangoModelFactory[Participant]):
    """A participant without consent. Bypasses enrol_participant: use it for test setup."""

    class Meta:
        model = Participant

    household = SubFactory(HouseholdFactory)
    cohort = LazyAttribute(lambda o: CohortFactory(programme=o.household.programme))
    code = Sequence(lambda n: f"TST-2026-{n:06d}")
    first_name = Faker("first_name")
    last_name = Faker("last_name")
    sex = Sex.FEMALE
    year_of_birth = 1990


class ParticipantIdentityFactory(DjangoModelFactory[ParticipantIdentity]):
    class Meta:
        model = ParticipantIdentity

    participant = SubFactory(ParticipantFactory)
    national_id = Sequence(lambda n: f"{n:08d}")
    phone_number = Sequence(lambda n: f"+254700{n:06d}")


class ConsentRecordFactory(DjangoModelFactory[ConsentRecord]):
    class Meta:
        model = ConsentRecord

    participant = SubFactory(ParticipantFactory)
    consent_version = "v1"
    obtained_at = dt.datetime(2026, 1, 15, 9, tzinfo=dt.UTC)
    obtained_by = SubFactory(UserFactory)
    method = ConsentMethod.SIGNED
