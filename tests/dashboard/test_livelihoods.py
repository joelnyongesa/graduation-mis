"""Businesses and savings groups pages (wireframes 07, 08, 09; ADR 0016)."""

import datetime as dt
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

from apps.core.models import Role
from apps.livelihoods.models import BusinessStatus, Disbursement, SavingsEntryType
from tests.dashboard.conftest import build_side
from tests.livelihoods.factories import (
    BusinessFactory,
    SavingsEntryFactory,
    SavingsGroupMembershipFactory,
)

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)


def url(name, world, *args):
    return reverse(f"dashboard:{name}", args=[world.programme.code, *args])


def htmx(client, path, **kwargs):
    return client.get(path, HTTP_HX_REQUEST="true", **kwargs)


# --- businesses list


def test_admin_sees_every_business_with_seed_capital_and_tranches(world):
    body = world.client(ADMIN).get(url("businesses", world)).content.decode()

    assert world.a.business.name in body and world.b.business.name in body
    planned = world.programme.seed_capital_tranche_amount * world.programme.seed_capital_tranches
    assert "2 active" in body
    assert "15,000.00" in body  # one factory tranche recorded per business
    assert f"of  {planned:,.2f}" in body  # the programme's planned seed capital
    assert "1 of 2 tranches disbursed" in body


def test_field_mentor_lists_only_businesses_in_assigned_areas(world):
    body = world.client(MENTOR).get(url("businesses", world)).content.decode()

    assert world.a.business.name in body
    assert world.b.business.name not in body


def test_government_viewer_cannot_open_the_businesses_list(world):
    assert world.client(VIEWER).get(url("businesses", world)).status_code == 403


def test_status_chip_shows_the_struggling_count_and_filters(world):
    world.b.business.status = BusinessStatus.STRUGGLING
    world.b.business.save()
    client = world.client(ME)

    page = client.get(url("businesses", world)).content.decode()
    filtered = client.get(url("businesses", world), {"status": "struggling"}).content.decode()

    assert "Struggling · 1" in page
    assert world.b.business.name in filtered
    assert world.a.business.name not in filtered


def test_search_matches_name_or_code(world):
    client = world.client(ME)

    by_code = client.get(url("businesses", world), {"q": world.a.business.code}).content.decode()

    assert world.a.business.name in by_code
    assert world.b.business.name not in by_code


def test_type_chip_filters_by_type(world):
    world.b.business.type = "livestock"
    world.b.business.save()

    body = world.client(ME).get(url("businesses", world), {"type": "livestock"}).content.decode()

    assert world.b.business.name in body
    assert world.a.business.name not in body


def test_empty_result_shows_the_designed_empty_state(world):
    body = world.client(ME).get(url("businesses", world), {"q": "zzz-none"}).content.decode()

    assert "No businesses match these filters" in body


def test_load_more_returns_only_the_next_cards(world):
    for i in range(12):
        BusinessFactory(programme=world.programme, name=f"Extra {i:02d}")
    client = world.client(ME)

    first = client.get(url("businesses", world)).content.decode()
    more = htmx(client, url("businesses", world), data={"page": 2}).content.decode()

    assert "Load more businesses" in first
    assert "<html" not in more
    assert 'hx-swap-oob="true"' in more
    assert "Extra 11" in more or "Extra 10" in more


def test_closed_business_shows_when_it_closed(world):
    from apps.livelihoods.services import set_business_status

    set_business_status(world.a.business, BusinessStatus.CLOSED)

    body = world.client(ME).get(url("businesses", world)).content.decode()

    assert "Closed" in body


def test_list_query_count_does_not_grow_with_rows(world, django_assert_max_num_queries):
    for i in range(6):
        build_side(world.programme, f"7{i:07d}")
    client = world.client(ME)

    with django_assert_max_num_queries(14):
        assert client.get(url("businesses", world)).status_code == 200


# --- business detail


def test_detail_shows_stats_owner_and_disbursements(world):
    body = world.client(ADMIN).get(url("business", world, world.a.business.pk)).content.decode()

    assert world.a.business.name in body
    assert "1 of 2" in body
    assert world.a.participant.code in body
    assert "Record tranche" in body
    assert "Change status" in body


def test_field_mentor_cannot_open_a_business_outside_assigned_areas(world):
    client = world.client(MENTOR)

    assert client.get(url("business", world, world.a.business.pk)).status_code == 200
    assert client.get(url("business", world, world.b.business.pk)).status_code == 404


def test_field_mentor_sees_no_tranche_or_status_controls(world):
    body = world.client(MENTOR).get(url("business", world, world.a.business.pk)).content.decode()

    assert "Record tranche" not in body
    assert "Change status" not in body


def test_detail_lists_visits_with_source_and_checklist(world):
    from apps.monitoring.models import CHECKLIST_ITEMS, MentorVisit

    MentorVisit.objects.create(
        business=world.a.business,
        mentor=world.users[MENTOR],
        visited_on=dt.date(2026, 5, 1),
        checklist={item: item != "separate_cash_box" for item in CHECKLIST_ITEMS},
        notes="Restocked flour.",
        source="kobo",
    )

    body = world.client(ME).get(url("business", world, world.a.business.pk)).content.decode()

    assert "via Kobo" in body
    assert "Restocked flour." in body
    assert "Separate cash box ✗" in body
    assert "Business open today ✓" in body


def test_tranche_form_opens_inline_with_htmx(world):
    response = htmx(
        world.client(ME), url("business", world, world.a.business.pk), data={"form": "tranche"}
    )

    body = response.content.decode()
    assert "<html" not in body
    assert "Save tranche 2" in body


def test_recording_a_tranche_saves_the_next_number(world):
    response = world.client(ME).post(
        url("record-tranche", world, world.a.business.pk),
        {"amount": "15,000", "disbursed_on": "2026-06-01"},
    )

    assert response.status_code == 302
    assert "saved=2" in response["Location"]
    tranche = Disbursement.objects.get(business=world.a.business, tranche_number=2)
    assert tranche.amount == Decimal("15000.00")
    assert tranche.recorded_by == world.users[ME]


def test_recording_a_tranche_with_htmx_returns_the_card_with_a_status_message(world):
    response = world.client(ADMIN).post(
        url("record-tranche", world, world.a.business.pk),
        {"amount": "15000", "disbursed_on": "2026-06-01"},
        HTTP_HX_REQUEST="true",
    )

    body = response.content.decode()
    assert "<html" not in body
    assert "Tranche 2 saved. All seed capital for this business is now recorded." in body


def test_tranche_for_a_closed_business_shows_the_designed_error(world):
    world.a.business.status = BusinessStatus.CLOSED
    world.a.business.save()

    response = world.client(ME).post(
        url("record-tranche", world, world.a.business.pk),
        {"amount": "15000", "disbursed_on": "2026-06-01"},
    )

    assert response.status_code == 200
    assert "Tranche 2 could not be saved" in response.content.decode()
    assert not Disbursement.objects.filter(business=world.a.business, tranche_number=2).exists()


def test_tranche_needs_a_positive_amount(world):
    response = world.client(ME).post(
        url("record-tranche", world, world.a.business.pk),
        {"amount": "0", "disbursed_on": "2026-06-01"},
        HTTP_HX_REQUEST="true",
    )

    assert 'aria-invalid="true"' in response.content.decode()
    assert Disbursement.objects.filter(business=world.a.business).count() == 1


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_roles_without_disbursement_rights_cannot_record_tranches(world, role):
    response = world.client(role).post(
        url("record-tranche", world, world.a.business.pk),
        {"amount": "15000", "disbursed_on": "2026-06-01"},
    )

    assert response.status_code == 403
    assert Disbursement.objects.filter(business=world.a.business).count() == 1


def test_programme_admin_changes_a_business_status(world):
    response = world.client(ADMIN).post(
        url("business-status", world, world.a.business.pk), {"status": "struggling"}
    )

    world.a.business.refresh_from_db()
    assert response.status_code == 302
    assert world.a.business.status == BusinessStatus.STRUGGLING
    assert world.a.business.status_changed_on is not None


@pytest.mark.parametrize("role", [MENTOR, VIEWER])
def test_other_roles_cannot_change_a_business_status(world, role):
    response = world.client(role).post(
        url("business-status", world, world.a.business.pk), {"status": "closed"}
    )

    world.a.business.refresh_from_db()
    assert response.status_code == 403
    assert world.a.business.status == BusinessStatus.ACTIVE


def test_detail_query_count_is_bounded(world, django_assert_max_num_queries):
    client = world.client(ME)

    with django_assert_max_num_queries(18):
        assert client.get(url("business", world, world.a.business.pk)).status_code == 200


# --- savings groups


@pytest.fixture
def ledger_world(world):
    group = world.a.group
    one = SavingsGroupMembershipFactory(group=group, participant=world.a.participant)
    two = SavingsGroupMembershipFactory(
        group=group,
        participant=world.b.participant,
        left_on=dt.date(2026, 3, 1),
    )
    for amount in ("500", "700"):
        SavingsEntryFactory(group=group, member=one.participant, amount=Decimal(amount))
    SavingsEntryFactory(
        group=group,
        member=one.participant,
        entry_type=SavingsEntryType.LOAN_ISSUED,
        amount=Decimal("1000"),
    )
    SavingsEntryFactory(
        group=group,
        member=one.participant,
        entry_type=SavingsEntryType.LOAN_REPAID,
        amount=Decimal("400"),
    )
    SavingsEntryFactory(group=group, member=two.participant, amount=Decimal("300"))
    return world


def test_savings_group_totals_follow_the_ledger(ledger_world):
    from apps.livelihoods.selectors import group_ledger

    ledger = group_ledger(ledger_world.a.group, year=2026)

    assert ledger.saved == Decimal("1500")
    assert ledger.outstanding == Decimal("600")
    assert ledger.cash_in_box == Decimal("900")
    assert ledger.repaid == Decimal("400")
    assert ledger.active_members == 1
    assert ledger.left_this_year == 1
    assert ledger.open_loans == 1
    assert ledger.loan_share == 40


def test_savings_group_page_shows_totals_members_and_ledger(ledger_world):
    w = ledger_world
    body = w.client(ME).get(url("savings-group", w, w.a.group.pk)).content.decode()

    assert w.a.group.name in body
    assert "1,500" in body
    assert "Cash in box" in body and "(60%)" in body
    assert "Left 1 Mar 2026" in body
    assert "Loan repaid" in body
    assert "1 left this year" in body


def test_savings_groups_route_opens_the_first_group_in_scope(world):
    response = world.client(MENTOR).get(url("savings-groups", world))

    assert response["Location"] == url("savings-group", world, world.a.group.pk)


def test_switch_group_goes_to_the_chosen_group(world):
    response = world.client(ME).get(url("savings-groups", world), {"group": str(world.b.group.pk)})

    assert response["Location"] == url("savings-group", world, world.b.group.pk)


def test_switch_group_ignores_groups_outside_scope(world):
    response = world.client(MENTOR).get(
        url("savings-groups", world), {"group": str(world.b.group.pk)}
    )

    assert response["Location"] == url("savings-group", world, world.a.group.pk)


def test_field_mentor_cannot_open_a_group_outside_assigned_areas(world):
    assert (
        world.client(MENTOR).get(url("savings-group", world, world.b.group.pk)).status_code == 404
    )


def test_government_viewer_cannot_open_savings_groups(world):
    assert (
        world.client(VIEWER).get(url("savings-group", world, world.a.group.pk)).status_code == 403
    )


def test_no_groups_shows_an_empty_state(programme):
    from tests.factories import ProgrammeMembershipFactory

    membership = ProgrammeMembershipFactory(programme=programme, role=ME)
    client = Client()
    client.force_login(membership.user)

    body = client.get(reverse("dashboard:savings-groups", args=[programme.code])).content.decode()

    assert "No savings groups yet" in body
