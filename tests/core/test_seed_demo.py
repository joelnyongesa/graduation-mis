"""seed_demo: both demo programmes, demo accounts, idempotency and safe reset (ADR 0007)."""

import pytest
from django.contrib.auth import authenticate
from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.core.demo import DEMO_USERS
from apps.core.demo_data import KADUNA, KENYA
from apps.core.models import AdminArea, Programme, Role, User
from apps.livelihoods.models import Business, Disbursement, SavingsEntry, SavingsGroup
from apps.monitoring.models import (
    GraduationCriterion,
    GraduationRecord,
    MentorVisit,
    OutcomeSurvey,
)
from apps.monitoring.services import business_in_mentor_scope
from apps.participants.models import ConsentRecord, Household, Participant
from tests.factories import ProgrammeFactory

pytestmark = pytest.mark.django_db

DEMO_PASSWORD = "a-long-demo-passphrase-42"


def seed(*args):
    call_command("seed_demo", "--households", "10", *args)


def test_seed_creates_both_programmes_with_different_level_names():
    seed()

    kenya = Programme.objects.get(code=KENYA["code"])
    kaduna = Programme.objects.get(code=KADUNA["code"])
    assert kenya.admin_level_names == ["County", "Sub-county", "Ward", "Village"]
    assert kaduna.admin_level_names == ["State", "LGA", "Ward", "Community"]


@pytest.mark.parametrize("config", [KENYA, KADUNA], ids=["kenya", "kaduna"])
def test_seed_creates_geography_households_and_consented_participants(config):
    seed()

    programme = Programme.objects.get(code=config["code"])
    lowest = len(programme.admin_level_names) - 1
    assert AdminArea.objects.filter(programme=programme, level=lowest).count() == 24
    households = Household.objects.filter(programme=programme)
    assert households.count() == 10
    assert all(h.area.level == lowest for h in households.select_related("area"))
    participants = Participant.objects.filter(household__programme=programme)
    assert participants.count() == 10
    assert ConsentRecord.objects.filter(participant__in=participants).count() == 10
    assert programme.cohorts.count() == 2
    assert all(p.code.startswith(f"{config['code_prefix']}-") for p in participants)


def test_seed_creates_one_account_per_role_in_both_programmes():
    seed()

    for email, role in DEMO_USERS.items():
        user = User.objects.get(email=email)
        assert set(user.memberships.values_list("role", flat=True)) == {role}
        assert user.memberships.count() == 2
        assert not user.is_staff
    mentor = User.objects.get(email="mentor.demo@example.org")
    for membership in mentor.memberships.all():
        assert membership.role == Role.FIELD_MENTOR
        assert membership.areas.count() == 1


def test_seed_is_idempotent():
    seed()
    counts = (
        Programme.objects.count(),
        AdminArea.objects.count(),
        Household.objects.count(),
        Participant.objects.count(),
        User.objects.count(),
    )

    seed()

    assert counts == (
        Programme.objects.count(),
        AdminArea.objects.count(),
        Household.objects.count(),
        Participant.objects.count(),
        User.objects.count(),
    )


def test_seed_is_deterministic():
    seed()
    first = sorted(Participant.objects.values_list("last_name", "year_of_birth"))
    with override_settings(DEBUG=True):
        seed("--reset")

    assert sorted(Participant.objects.values_list("last_name", "year_of_birth")) == first


def test_without_demo_mode_demo_accounts_cannot_sign_in():
    seed()

    user = User.objects.get(email="admin.demo@example.org")
    assert not user.has_usable_password()


@override_settings(DEMO_MODE=True, DEMO_USER_PASSWORD=DEMO_PASSWORD)
def test_with_demo_mode_demo_accounts_sign_in_with_the_configured_password():
    seed()

    for email in DEMO_USERS:
        assert authenticate(username=email, password=DEMO_PASSWORD) is not None


@pytest.mark.parametrize("password", ["", "short", "password123"])
def test_demo_mode_refuses_a_missing_or_weak_password(password):
    with (
        override_settings(DEMO_MODE=True, DEMO_USER_PASSWORD=password),
        pytest.raises(CommandError, match="DEMO_USER_PASSWORD"),
    ):
        seed()

    assert not Programme.objects.exists()


def test_reset_is_refused_unless_demo_mode_or_debug():
    seed()

    with pytest.raises(CommandError, match="--reset is allowed only"):
        seed("--reset")

    assert Household.objects.count() == 20


@override_settings(DEBUG=True)
def test_reset_recreates_demo_data_and_leaves_other_programmes_alone():
    other = ProgrammeFactory(code="OTHER-GRAD")
    seed()

    call_command("seed_demo", "--households", "5", "--reset")

    assert Programme.objects.filter(pk=other.pk).exists()
    assert Household.objects.count() == 10
    assert Participant.objects.count() == 10


def test_households_must_be_positive():
    with pytest.raises(CommandError, match="at least 1"):
        call_command("seed_demo", "--households", "0")


# --- Phase 4: livelihoods, monitoring and graduation ---------------------------------------------
# One seed shared by all checks: seeding with livelihoods is slow (about 0.3 s per household).


def test_seed_creates_livelihoods_visits_surveys_and_graduations_once():
    call_command("seed_demo", "--households", "24")
    programmes = Programme.objects.filter(code__in=[KENYA["code"], KADUNA["code"]])
    for programme in programmes:
        assert Business.objects.filter(programme=programme).exists()
        assert Disbursement.objects.filter(business__programme=programme).exists()
        assert SavingsGroup.objects.filter(programme=programme).exists()
        assert SavingsEntry.objects.filter(group__programme=programme).exists()
        assert OutcomeSurvey.objects.filter(household__programme=programme).exists()
        assert GraduationCriterion.objects.filter(programme=programme).count() == 7

    records = GraduationRecord.objects.filter(household__programme__in=programmes)
    assert records.exists()
    for record in records:
        assert record.result["eligible"] is True
        assert {p.cohort.name for p in record.household.participants.all()} == {"2025 cohort"}

    visits = MentorVisit.objects.filter(business__programme__in=programmes)
    assert visits.exists()
    for visit in visits.select_related("business", "mentor"):
        assert business_in_mentor_scope(visit.business, visit.mentor)

    counts = (Business.objects.count(), OutcomeSurvey.objects.count(), records.count())
    call_command("seed_demo", "--households", "24")
    assert (Business.objects.count(), OutcomeSurvey.objects.count(), records.count()) == counts


@override_settings(DEMO_MODE=True, DEMO_USER_PASSWORD=DEMO_PASSWORD)
def test_reset_removes_livelihoods_and_reseeds():
    call_command("seed_demo", "--households", "6")
    first_business = Business.objects.order_by("code").first()
    call_command("seed_demo", "--households", "6", "--reset")
    assert not Business.objects.filter(pk=first_business.pk).exists()
    assert Business.objects.exists()
    assert Household.objects.count() == 12  # 6 per programme
