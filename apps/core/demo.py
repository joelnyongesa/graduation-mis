"""Synthetic demo data for the two demo programmes (SPEC.md §16 Phase 2, ADR 0007).

Seeds the whole system, so it is the one module in `core` that imports other apps' services.
Everything is created through the normal services, so the demo data obeys the same rules as
real data. Generation is deterministic (seeded random numbers), so two runs give the same data.
"""

from __future__ import annotations

import copy
import datetime as dt
import logging
import random
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from auditlog.context import disable_auditlog
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from faker import Faker

from apps.participants.models import (
    Cohort,
    ConsentMethod,
    ConsentRecord,
    Household,
    Participant,
    ParticipantIdentity,
    Sex,
)
from apps.participants.services import (
    ConsentInput,
    IdentityInput,
    PersonInput,
    enrol_participant,
    register_household,
)

from . import demo_livelihoods
from .demo_data import DEMO_PROGRAMMES
from .models import AdminArea, CodeSequence, Programme, ProgrammeMembership, Role, User
from .services import set_membership_areas

logger = logging.getLogger(__name__)

# One account per role (ADR 0007). example.org is reserved for documentation.
DEMO_USERS: dict[str, Role] = {
    "admin.demo@example.org": Role.PROGRAMME_ADMIN,
    "me.demo@example.org": Role.ME_OFFICER,
    "mentor.demo@example.org": Role.FIELD_MENTOR,
    "viewer.demo@example.org": Role.GOVERNMENT_VIEWER,
}
CONSENT_COLLECTOR = "me.demo@example.org"  # also records disbursements and graduations
MENTOR = "mentor.demo@example.org"
CONSENT_VERSION = "v1.0"

# Real names for the top level only; every lower level gets an obviously synthetic name, so the
# demo never claims that a real place lies inside a real county or state.
TOP_LEVEL_AREAS: dict[str, list[str]] = {"kenya": ["Marsabit", "Turkana"], "kaduna": ["Kaduna"]}
# Children per area at each level below the top, giving 24 lowest-level areas per programme.
BRANCHING: dict[str, list[int]] = {"kenya": [2, 2, 3], "kaduna": [3, 2, 4]}

COHORTS: list[tuple[str, dt.date, dt.date]] = [
    ("2025 cohort", dt.date(2025, 2, 1), dt.date(2026, 7, 31)),
    ("2026 cohort", dt.date(2026, 3, 1), dt.date(2027, 8, 31)),
]

# Synthetic identity formats; not the real format of any national ID scheme.
PHONE_PREFIX: dict[str, str] = {"kenya": "+2547", "kaduna": "+23480"}
FAKER_LOCALES: dict[str, list[str]] = {"kenya": ["en_KE"], "kaduna": ["ha_NG", "en_NG"]}
WITHOUT_IDENTITY_SHARE = 0.1


class DemoError(Exception):
    """Seeding cannot go ahead, e.g. a missing or weak demo password."""


@dataclass
class SeedSummary:
    households_created: dict[str, int] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    livelihoods: dict[str, demo_livelihoods.LivelihoodsSummary] = field(default_factory=dict)


def check_demo_password() -> str | None:
    """Return the password for demo accounts, or None when DEMO_MODE is off (no login)."""
    if not settings.DEMO_MODE:
        return None
    password: str = settings.DEMO_USER_PASSWORD
    if not password:
        raise DemoError("DEMO_MODE is on but DEMO_USER_PASSWORD is empty.")
    try:
        validate_password(password)
    except ValidationError as exc:
        raise DemoError(f"DEMO_USER_PASSWORD is too weak: {' '.join(exc.messages)}") from exc
    return password


def seed(*, households: int = 300) -> SeedSummary:
    """Create or update both demo programmes.

    Households are only added to an empty programme; livelihoods, surveys and graduations only to
    a programme without businesses.
    """
    password = check_demo_password()
    summary = SeedSummary()
    with disable_auditlog(), transaction.atomic():
        users = _upsert_users(password)
        for name, config in DEMO_PROGRAMMES.items():
            programme = _upsert_programme(config)
            lowest = _upsert_areas(programme, name)
            cohorts = _upsert_cohorts(programme)
            _upsert_memberships(programme, users)
            if programme.households.exists():
                summary.skipped.append(programme.code)
            else:
                _create_households(
                    programme, name, lowest, cohorts, users[CONSENT_COLLECTOR], households
                )
                summary.households_created[programme.code] = households
            livelihoods = demo_livelihoods.seed_programme(
                programme, name, recorder=users[CONSENT_COLLECTOR], mentor=users[MENTOR]
            )
            if livelihoods is not None:
                summary.livelihoods[programme.code] = livelihoods
    return summary


def reset() -> None:
    """Delete the demo programmes, their data and the demo accounts. Nothing else is touched.

    Allowed only when DEMO_MODE or DEBUG is on, so a real deployment cannot be wiped by mistake.
    """
    if not (settings.DEMO_MODE or settings.DEBUG):
        raise DemoError("--reset is allowed only when DEMO_MODE or DEBUG is True.")
    codes = [config["code"] for config in DEMO_PROGRAMMES.values()]
    with disable_auditlog(), transaction.atomic():
        programmes = Programme.objects.filter(code__in=codes)
        demo_livelihoods.reset(programmes)
        participants = Participant.objects.filter(household__programme__in=programmes)
        ConsentRecord.objects.filter(participant__in=participants).delete()
        ParticipantIdentity.objects.filter(participant__in=participants).delete()
        participants.delete()
        Household.objects.filter(programme__in=programmes).delete()
        Cohort.objects.filter(programme__in=programmes).delete()
        ProgrammeMembership.objects.filter(programme__in=programmes).delete()
        areas = AdminArea.objects.filter(programme__in=programmes)
        # Parents are protected while they have children, so delete from the bottom up.
        for level in sorted(set(areas.values_list("level", flat=True)), reverse=True):
            areas.filter(level=level).delete()
        CodeSequence.objects.filter(programme__in=programmes).delete()
        programmes.delete()
        User.objects.filter(email__in=DEMO_USERS, memberships__isnull=True).delete()
    logger.info("Demo data reset")


def _upsert_users(password: str | None) -> dict[str, User]:
    users = {}
    for email in DEMO_USERS:
        user, _ = User.objects.get_or_create(
            email=email, defaults={"full_name": email.split(".")[0].title() + " (demo)"}
        )
        if password is None:
            user.set_unusable_password()
        else:
            user.set_password(password)
        user.save(update_fields=["password", "updated_at"])
        users[email] = user
    return users


def _upsert_programme(config: dict[str, Any]) -> Programme:
    fields = copy.deepcopy(config)
    code = fields.pop("code")
    programme = Programme.objects.filter(code=code).first() or Programme(code=code)
    for key, value in fields.items():
        setattr(programme, key, value)
    programme.full_clean()  # refuses e.g. changed questions once households exist
    programme.save()
    return programme


def _upsert_areas(programme: Programme, name: str) -> list[AdminArea]:
    """Build the geography tree; return the lowest-level areas."""
    level_areas: list[AdminArea] = []
    for i, top_name in enumerate(TOP_LEVEL_AREAS[name], start=1):
        level_areas.append(_upsert_area(programme, None, top_name, f"{programme.code_prefix}-{i}"))
    for level, children in enumerate(BRANCHING[name], start=1):
        level_name = programme.admin_level_names[level]
        next_level = []
        for parent in level_areas:
            suffix = parent.code.split("-", 1)[1]
            for n in range(1, children + 1):
                label = f"{suffix.replace('-', '.')}.{n}"
                next_level.append(
                    _upsert_area(programme, parent, f"{level_name} {label}", f"{parent.code}-{n}")
                )
        level_areas = next_level
    return level_areas


def _upsert_area(programme: Programme, parent: AdminArea | None, name: str, code: str) -> AdminArea:
    area = AdminArea.objects.filter(programme=programme, code=code).first()
    if area is None:
        level = 0 if parent is None else parent.level + 1
        area = AdminArea(programme=programme, parent=parent, level=level, name=name, code=code)
        area.full_clean()
        area.save()
    return area


def _upsert_cohorts(programme: Programme) -> list[Cohort]:
    cohorts = []
    for name, start, end in COHORTS:
        cohort, _ = Cohort.objects.get_or_create(
            programme=programme, name=name, defaults={"start_date": start, "end_date": end}
        )
        cohorts.append(cohort)
    return cohorts


def _upsert_memberships(programme: Programme, users: dict[str, User]) -> None:
    # The mentor covers one ward (level 2 in both demo programmes) and everything below it.
    mentor_areas = list(programme.admin_areas.filter(level=2).order_by("code")[:1])
    for email, role in DEMO_USERS.items():
        membership, _ = ProgrammeMembership.objects.update_or_create(
            user=users[email], programme=programme, defaults={"role": role}
        )
        set_membership_areas(membership, mentor_areas if role == Role.FIELD_MENTOR else [])


def _create_households(
    programme: Programme,
    name: str,
    lowest: list[AdminArea],
    cohorts: list[Cohort],
    collector: User,
    count: int,
) -> None:
    rng = random.Random(f"graduation-mis-demo-{name}")  # noqa: S311 (synthetic data, not security)
    fake = Faker(FAKER_LOCALES[name])
    fake.seed_instance(f"graduation-mis-demo-{name}")
    questions = programme.eligibility_questions["questions"]
    tz = ZoneInfo(programme.timezone)
    for i in range(count):
        answers = {
            q["key"]: rng.random() < 0.6
            if q["type"] == "boolean"
            else rng.choice(q["options"])["value"]
            for q in questions
        }
        household = register_household(
            programme=programme,
            area=lowest[i % len(lowest)],
            size=rng.randint(1, 9),
            eligibility_answers=answers,
        )
        cohort = cohorts[i % len(cohorts)]
        sex = rng.choice([Sex.FEMALE, Sex.FEMALE, Sex.FEMALE, Sex.MALE])
        first_name = fake.first_name_female() if sex == Sex.FEMALE else fake.first_name_male()
        consent_day = cohort.start_date - dt.timedelta(days=rng.randint(3, 30))
        identity = None
        if rng.random() >= WITHOUT_IDENTITY_SHARE:
            identity = IdentityInput(
                national_id=str(rng.randrange(10**7, 10**8)),
                phone_number=PHONE_PREFIX[name] + "".join(rng.choices("0123456789", k=8)),
            )
        enrol_participant(
            household=household,
            cohort=cohort,
            person=PersonInput(
                first_name=first_name,
                last_name=fake.last_name(),
                sex=sex,
                year_of_birth=rng.randint(1965, 2005),
            ),
            identity=identity,
            consent=ConsentInput(
                consent_version=CONSENT_VERSION,
                obtained_at=dt.datetime.combine(consent_day, dt.time(10), tzinfo=tz),
                obtained_by=collector,
                method=rng.choice(list(ConsentMethod)),
            ),
        )
    logger.info("Seeded %s households for %s", count, programme.code)
