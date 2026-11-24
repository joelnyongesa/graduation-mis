"""Livelihoods services: businesses, disbursements and savings groups (SPEC.md §6.3)."""

import datetime as dt
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.livelihoods.models import (
    Business,
    BusinessStatus,
    BusinessType,
    Disbursement,
    SavingsEntry,
    SavingsEntryType,
    SavingsGroup,
    SavingsGroupMembership,
)
from apps.livelihoods.services import (
    add_savings_group_member,
    form_savings_group,
    leave_savings_group,
    record_disbursement,
    record_savings_entry,
    register_business,
    set_business_status,
)
from apps.participants.models import ExitReason, ParticipantStatus
from tests.factories import (
    AdminAreaFactory,
    ParticipantFactory,
    ProgrammeFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)
from tests.livelihoods.factories import (
    BusinessFactory,
    SavingsGroupFactory,
    SavingsGroupMembershipFactory,
)

pytestmark = pytest.mark.django_db

START = dt.date(2026, 2, 1)


def today(programme):
    return timezone.localdate(timezone=ZoneInfo(programme.timezone))


def participant_in(programme, **fields):
    return ParticipantFactory(household__programme=programme, **fields)


def exited_participant_in(programme):
    return participant_in(
        programme, status=ParticipantStatus.EXITED, exit_reason=ExitReason.MOVED_AWAY
    )


def errors_of(exc_info):
    return exc_info.value.message_dict


# --- register_business


def register(programme, owners, **fields):
    defaults = {"name": "Mama Mboga stall", "type": BusinessType.RETAIL, "start_date": START}
    return register_business(programme=programme, owners=owners, **(defaults | fields))


@pytest.mark.parametrize("owner_count", [1, 2, 3])
def test_business_can_have_one_to_three_owners(programme, owner_count):
    owners = [participant_in(programme) for _ in range(owner_count)]

    business = register(programme, owners)

    business.refresh_from_db()
    assert business.code.startswith(f"{programme.code_prefix}-")
    assert business.code.endswith("-000001")
    assert business.status == BusinessStatus.ACTIVE
    assert set(business.owners.all()) == set(owners)


def test_business_codes_follow_their_own_sequence(programme):
    first = register(programme, [participant_in(programme)])
    second = register(programme, [participant_in(programme)], name="Second")

    assert first.code.endswith("-000001")
    assert second.code.endswith("-000002")


def test_business_cannot_have_more_than_three_owners(programme):
    owners = [participant_in(programme) for _ in range(4)]

    with pytest.raises(ValidationError) as exc:
        register(programme, owners)

    assert "owners" in errors_of(exc)
    assert not Business.objects.exists()


def test_business_must_have_an_owner(programme):
    with pytest.raises(ValidationError) as exc:
        register(programme, [])

    assert "owners" in errors_of(exc)


def test_business_cannot_list_the_same_owner_twice(programme):
    owner = participant_in(programme)

    with pytest.raises(ValidationError) as exc:
        register(programme, [owner, owner])

    assert "owners" in errors_of(exc)


def test_business_owners_must_be_in_the_programme(programme):
    outsider = ParticipantFactory()  # a participant of another programme

    with pytest.raises(ValidationError) as exc:
        register(programme, [participant_in(programme), outsider])

    assert "owners" in errors_of(exc)
    assert not Business.objects.exists()


def test_exited_participant_cannot_own_a_business(programme):
    with pytest.raises(ValidationError) as exc:
        register(programme, [exited_participant_in(programme)])

    assert "owners" in errors_of(exc)


def test_business_type_must_be_a_known_choice(programme):
    with pytest.raises(ValidationError) as exc:
        register(programme, [participant_in(programme)], type="mining")

    assert "type" in errors_of(exc)
    assert not Business.objects.exists()


# --- set_business_status


def test_business_status_can_be_changed():
    business = BusinessFactory()

    set_business_status(business, BusinessStatus.STRUGGLING)

    business.refresh_from_db()
    assert business.status == BusinessStatus.STRUGGLING
    assert business.status_changed_on is not None


def test_setting_the_same_status_keeps_the_change_date():
    business = BusinessFactory()

    set_business_status(business, BusinessStatus.ACTIVE)

    business.refresh_from_db()
    assert business.status_changed_on is None


def test_business_status_must_be_a_known_choice():
    with pytest.raises(ValidationError):
        set_business_status(BusinessFactory(), "dormant")


# --- record_disbursement


@pytest.fixture
def business(programme):
    return BusinessFactory(programme=programme, start_date=START)


@pytest.fixture
def recorder(programme):
    return ProgrammeMembershipFactory(programme=programme).user


def disburse(business, recorder, **fields):
    defaults = {"amount": Decimal("15000.00"), "disbursed_on": dt.date(2026, 3, 1)}
    return record_disbursement(business=business, recorded_by=recorder, **(defaults | fields))


def test_tranches_are_numbered_one_then_two(business, recorder):
    first = disburse(business, recorder)
    second = disburse(business, recorder, amount=Decimal("10000.50"))

    assert (first.tranche_number, second.tranche_number) == (1, 2)
    second.refresh_from_db()
    assert second.amount == Decimal("10000.50")
    assert second.recorded_by == recorder


def test_tranche_numbers_are_per_business(business, recorder):
    disburse(business, recorder)
    other = BusinessFactory(programme=business.programme, start_date=START)

    assert disburse(other, recorder).tranche_number == 1


def test_closed_business_refuses_disbursements(business, recorder):
    set_business_status(business, BusinessStatus.CLOSED)

    with pytest.raises(ValidationError) as exc:
        disburse(business, recorder)

    assert "business" in errors_of(exc)
    assert not Disbursement.objects.exists()


def test_struggling_business_can_still_receive_disbursements(business, recorder):
    set_business_status(business, BusinessStatus.STRUGGLING)

    assert disburse(business, recorder).tranche_number == 1


@pytest.mark.parametrize("amount", [Decimal("0"), Decimal("-100.00")])
def test_disbursement_amount_must_be_positive(business, recorder, amount):
    with pytest.raises(ValidationError) as exc:
        disburse(business, recorder, amount=amount)

    assert "amount" in errors_of(exc)


def test_disbursement_cannot_be_in_the_future(business, recorder, programme):
    with pytest.raises(ValidationError) as exc:
        disburse(business, recorder, disbursed_on=today(programme) + dt.timedelta(days=1))

    assert "disbursed_on" in errors_of(exc)


def test_disbursement_can_be_recorded_today(business, recorder, programme):
    assert disburse(business, recorder, disbursed_on=today(programme)).tranche_number == 1


def test_disbursement_cannot_be_before_the_business_started(business, recorder):
    with pytest.raises(ValidationError) as exc:
        disburse(business, recorder, disbursed_on=START - dt.timedelta(days=1))

    assert "disbursed_on" in errors_of(exc)


def test_disbursement_can_be_on_the_start_date(business, recorder):
    assert disburse(business, recorder, disbursed_on=START).disbursed_on == START


def test_disbursement_must_be_recorded_by_a_programme_member(business):
    outsider = ProgrammeMembershipFactory(programme=ProgrammeFactory()).user

    with pytest.raises(ValidationError) as exc:
        disburse(business, outsider)

    assert "recorded_by" in errors_of(exc)


def test_disbursement_cannot_be_recorded_by_a_user_without_memberships(business):
    with pytest.raises(ValidationError) as exc:
        disburse(business, UserFactory())

    assert "recorded_by" in errors_of(exc)


# --- form_savings_group


def test_savings_group_is_formed_with_a_code(programme):
    area = AdminAreaFactory(programme=programme)

    group = form_savings_group(programme=programme, name="Umoja", area=area, formed_on=START)

    group.refresh_from_db()
    assert group.code == f"{programme.code_prefix}-{today(programme).year}-000001"
    assert group.area == area


def test_savings_group_area_must_belong_to_the_programme(programme):
    other_area = AdminAreaFactory(programme=ProgrammeFactory())

    with pytest.raises(ValidationError) as exc:
        form_savings_group(programme=programme, name="Umoja", area=other_area, formed_on=START)

    assert "area" in errors_of(exc)
    assert not SavingsGroup.objects.exists()


def test_savings_group_cannot_be_formed_in_the_future(programme):
    with pytest.raises(ValidationError) as exc:
        form_savings_group(
            programme=programme,
            name="Umoja",
            area=AdminAreaFactory(programme=programme),
            formed_on=today(programme) + dt.timedelta(days=1),
        )

    assert "formed_on" in errors_of(exc)


def test_savings_group_name_must_be_unique_in_the_programme(programme):
    area = AdminAreaFactory(programme=programme)
    form_savings_group(programme=programme, name="Umoja", area=area, formed_on=START)

    with pytest.raises(ValidationError):
        form_savings_group(programme=programme, name="Umoja", area=area, formed_on=START)

    assert SavingsGroup.objects.count() == 1


# --- add_savings_group_member


@pytest.fixture
def group(programme):
    return SavingsGroupFactory(programme=programme, formed_on=START)


def test_participant_joins_a_savings_group(group, programme):
    participant = participant_in(programme)

    membership = add_savings_group_member(group=group, participant=participant, joined_on=START)

    assert membership.left_on is None
    assert list(group.members.all()) == [participant]


def test_member_from_another_programme_cannot_join(group):
    with pytest.raises(ValidationError) as exc:
        add_savings_group_member(group=group, participant=ParticipantFactory(), joined_on=START)

    assert "participant" in errors_of(exc)
    assert not SavingsGroupMembership.objects.exists()


def test_exited_participant_cannot_join_a_savings_group(group, programme):
    with pytest.raises(ValidationError) as exc:
        add_savings_group_member(
            group=group, participant=exited_participant_in(programme), joined_on=START
        )

    assert "participant" in errors_of(exc)


def test_participant_cannot_join_a_group_twice(group, programme):
    participant = participant_in(programme)
    add_savings_group_member(group=group, participant=participant, joined_on=START)

    with pytest.raises(ValidationError) as exc:
        add_savings_group_member(group=group, participant=participant, joined_on=START)

    assert "participant" in errors_of(exc)


def test_participant_can_rejoin_after_leaving(group, programme):
    participant = participant_in(programme)
    first = add_savings_group_member(group=group, participant=participant, joined_on=START)
    leave_savings_group(first, left_on=dt.date(2026, 3, 1))

    again = add_savings_group_member(
        group=group, participant=participant, joined_on=dt.date(2026, 4, 1)
    )

    assert again.pk != first.pk
    assert group.memberships.filter(participant=participant).count() == 2


def test_member_cannot_join_before_the_group_was_formed(group, programme):
    with pytest.raises(ValidationError) as exc:
        add_savings_group_member(
            group=group,
            participant=participant_in(programme),
            joined_on=START - dt.timedelta(days=1),
        )

    assert "joined_on" in errors_of(exc)


def test_member_cannot_join_in_the_future(group, programme):
    with pytest.raises(ValidationError) as exc:
        add_savings_group_member(
            group=group,
            participant=participant_in(programme),
            joined_on=today(programme) + dt.timedelta(days=1),
        )

    assert "joined_on" in errors_of(exc)


# --- leave_savings_group


def test_member_leaves_a_savings_group():
    membership = SavingsGroupMembershipFactory(joined_on=START)

    leave_savings_group(membership, left_on=dt.date(2026, 6, 30))

    membership.refresh_from_db()
    assert membership.left_on == dt.date(2026, 6, 30)


def test_member_cannot_leave_twice():
    membership = SavingsGroupMembershipFactory(joined_on=START, left_on=dt.date(2026, 3, 1))

    with pytest.raises(ValidationError) as exc:
        leave_savings_group(membership, left_on=dt.date(2026, 4, 1))

    assert "left_on" in errors_of(exc)


def test_member_cannot_leave_before_joining():
    membership = SavingsGroupMembershipFactory(joined_on=START)

    with pytest.raises(ValidationError) as exc:
        leave_savings_group(membership, left_on=START - dt.timedelta(days=1))

    assert "left_on" in errors_of(exc)
    membership.refresh_from_db()
    assert membership.left_on is None


# --- record_savings_entry


@pytest.fixture
def membership(group, programme):
    return SavingsGroupMembershipFactory(
        group=group, participant=participant_in(programme), joined_on=dt.date(2026, 3, 1)
    )


def save(membership, **fields):
    defaults = {
        "entry_type": SavingsEntryType.SAVING,
        "amount": Decimal("250.00"),
        "entry_date": dt.date(2026, 3, 15),
    }
    return record_savings_entry(
        group=membership.group, member=membership.participant, **(defaults | fields)
    )


@pytest.mark.parametrize("entry_type", list(SavingsEntryType))
def test_member_records_each_entry_type(membership, entry_type):
    entry = save(membership, entry_type=entry_type)

    entry.refresh_from_db()
    assert entry.entry_type == entry_type
    assert entry.amount == Decimal("250.00")


@pytest.mark.parametrize("on", [dt.date(2026, 3, 1), dt.date(2026, 5, 31)])
def test_entry_is_allowed_on_the_first_and_last_day_of_membership(membership, on):
    leave_savings_group(membership, left_on=dt.date(2026, 5, 31))

    assert save(membership, entry_date=on).entry_date == on


def test_entry_is_refused_before_the_member_joined(membership):
    with pytest.raises(ValidationError) as exc:
        save(membership, entry_date=dt.date(2026, 2, 28))

    assert "member" in errors_of(exc)
    assert not SavingsEntry.objects.exists()


def test_entry_is_refused_after_the_member_left(membership):
    leave_savings_group(membership, left_on=dt.date(2026, 5, 31))

    with pytest.raises(ValidationError) as exc:
        save(membership, entry_date=dt.date(2026, 6, 1))

    assert "member" in errors_of(exc)


def test_entry_is_refused_for_a_participant_who_never_joined(group, programme):
    with pytest.raises(ValidationError) as exc:
        record_savings_entry(
            group=group,
            member=participant_in(programme),
            entry_type=SavingsEntryType.SAVING,
            amount=Decimal("100.00"),
            entry_date=dt.date(2026, 3, 15),
        )

    assert "member" in errors_of(exc)


def test_membership_of_another_group_does_not_count(membership, programme):
    other_group = SavingsGroupFactory(programme=programme, formed_on=START)

    with pytest.raises(ValidationError) as exc:
        record_savings_entry(
            group=other_group,
            member=membership.participant,
            entry_type=SavingsEntryType.SAVING,
            amount=Decimal("100.00"),
            entry_date=dt.date(2026, 3, 15),
        )

    assert "member" in errors_of(exc)


@pytest.mark.parametrize("amount", [Decimal("0.00"), Decimal("-1.00")])
def test_savings_entry_amount_must_be_positive(membership, amount):
    with pytest.raises(ValidationError) as exc:
        save(membership, amount=amount)

    assert "amount" in errors_of(exc)


def test_savings_entry_cannot_be_in_the_future(membership, programme):
    with pytest.raises(ValidationError) as exc:
        save(membership, entry_date=today(programme) + dt.timedelta(days=1))

    assert "entry_date" in errors_of(exc)
