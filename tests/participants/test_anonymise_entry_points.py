"""Exit and anonymisation: visit notes, the management command and the admin action (ADR 0017)."""

import datetime as dt
from io import StringIO

import pytest
from auditlog.models import LogEntry
from django.contrib.contenttypes.models import ContentType
from django.core.management import CommandError, call_command
from django.urls import reverse

from apps.core.models import Role, User
from apps.monitoring.models import CHECKLIST_ITEMS, MentorVisit
from apps.participants.models import Participant, ParticipantIdentity
from apps.participants.services import ANONYMISED, anonymise_participant
from tests.factories import (
    ParticipantFactory,
    ParticipantIdentityFactory,
    ProgrammeMembershipFactory,
    UserFactory,
)
from tests.livelihoods.factories import BusinessFactory, BusinessOwnerFactory

pytestmark = pytest.mark.django_db

NOTES = "Asked Zawadi about the stock"


@pytest.fixture
def participant(programme):
    participant = ParticipantFactory(
        household__programme=programme, first_name="Zawadi", last_name="Kiprotich"
    )
    ParticipantIdentityFactory(participant=participant)
    return participant


def officer(participant, **user):
    programme = participant.household.programme
    return ProgrammeMembershipFactory(programme=programme, role=Role.ME_OFFICER, **user).user


def visit_to(business, day=1, notes=NOTES):
    return MentorVisit.objects.create(
        business=business,
        mentor=UserFactory(),
        visited_on=dt.date(2026, 3, day),
        checklist=dict.fromkeys(CHECKLIST_ITEMS, True),
        notes=notes,
    )


def reload(participant):
    return Participant.objects.get(pk=participant.pk)


# --- visit notes


def test_anonymising_clears_notes_of_visits_to_the_participants_businesses(participant):
    programme = participant.household.programme
    own = BusinessFactory(programme=programme)
    BusinessOwnerFactory(business=own, participant=participant)
    other = BusinessFactory(programme=programme)
    BusinessOwnerFactory(business=other)
    own_visits = [visit_to(own, 1), visit_to(own, 2)]
    other_visit = visit_to(other, 1)

    anonymise_participant(participant, "moved_away", by=officer(participant))

    for visit in own_visits:
        visit.refresh_from_db()
        assert visit.notes == ""
    other_visit.refresh_from_db()
    assert other_visit.notes == NOTES


def test_the_audit_log_never_holds_visit_notes(participant):
    business = BusinessFactory(programme=participant.household.programme)
    BusinessOwnerFactory(business=business, participant=participant)
    visit = visit_to(business)

    anonymise_participant(participant, "moved_away", by=officer(participant))

    entries = LogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(MentorVisit), object_pk=str(visit.pk)
    )
    assert entries.count() == 2  # create, then the cleared notes
    for entry in entries:
        assert NOTES not in str(entry.changes)


# --- management command


def run(*args, answer=None, monkeypatch=None):
    if answer is not None:
        monkeypatch.setattr("builtins.input", lambda _prompt: answer)
    out = StringIO()
    call_command("anonymise_participant", *args, stdout=out)
    return out.getvalue()


def test_command_anonymises_with_yes(participant):
    user = officer(participant)

    output = run(participant.code, "--reason", "moved_away", "--by", user.email, "--yes")

    reloaded = reload(participant)
    assert reloaded.first_name == ANONYMISED
    assert reloaded.anonymised_at is not None
    assert not ParticipantIdentity.objects.filter(participant=participant).exists()
    assert participant.code in output
    assert "Zawadi" not in output


def test_command_anonymises_when_the_code_is_typed_again(participant, monkeypatch):
    user = officer(participant)

    run(
        participant.code,
        "--reason",
        "deceased",
        "--by",
        user.email,
        answer=participant.code,
        monkeypatch=monkeypatch,
    )

    assert reload(participant).exit_reason == "deceased"


def test_command_changes_nothing_without_confirmation(participant, monkeypatch):
    user = officer(participant)

    with pytest.raises(CommandError, match="Not confirmed"):
        run(
            participant.code,
            "--reason",
            "moved_away",
            "--by",
            user.email,
            answer="no",
            monkeypatch=monkeypatch,
        )

    assert reload(participant).first_name == "Zawadi"


def test_command_refuses_an_unknown_code_or_user(participant):
    user = officer(participant)

    with pytest.raises(CommandError, match="No participant"):
        run("XXX-2026-000000", "--reason", "moved_away", "--by", user.email, "--yes")
    with pytest.raises(CommandError, match="No active user"):
        run(participant.code, "--reason", "moved_away", "--by", "nobody@example.org", "--yes")


@pytest.mark.parametrize("role", [Role.FIELD_MENTOR, Role.GOVERNMENT_VIEWER])
def test_command_refuses_a_user_whose_role_cannot_exit_participants(participant, role):
    programme = participant.household.programme
    user = ProgrammeMembershipFactory(programme=programme, role=role).user

    with pytest.raises(CommandError, match="may not"):
        run(participant.code, "--reason", "moved_away", "--by", user.email, "--yes")

    assert reload(participant).anonymised_at is None


def test_command_refuses_a_second_anonymisation(participant):
    user = officer(participant)
    run(participant.code, "--reason", "moved_away", "--by", user.email, "--yes")

    with pytest.raises(CommandError, match="already anonymised"):
        run(participant.code, "--reason", "moved_away", "--by", user.email, "--yes")


# --- admin action


@pytest.fixture
def admin_user(db):
    return User.objects.create_superuser("root@example.org", "pw-123456789")


def post_action(client, participant, *, follow=False, **extra):
    data = {"action": "anonymise_selected", "_selected_action": [str(participant.pk)], **extra}
    url = reverse("admin:participants_participant_changelist")
    return client.post(url, data, follow=follow)


def test_admin_action_asks_for_a_reason_and_confirmation_first(client, admin_user, participant):
    client.force_login(admin_user)

    response = post_action(client, participant)

    assert response.status_code == 200
    content = response.content.decode()
    assert participant.code in content
    assert "Zawadi" not in content
    assert 'name="reason"' in content
    assert reload(participant).anonymised_at is None


def test_admin_action_without_the_confirmation_box_changes_nothing(client, admin_user, participant):
    officer(participant, user=admin_user)
    client.force_login(admin_user)

    response = post_action(client, participant, post="yes", reason="moved_away")

    assert response.status_code == 200
    assert reload(participant).anonymised_at is None


def test_admin_action_anonymises_for_a_member_who_may_enrol(client, admin_user, participant):
    officer(participant, user=admin_user)
    client.force_login(admin_user)

    response = post_action(client, participant, post="yes", reason="moved_away", confirm="on")

    assert response.status_code == 302
    assert reload(participant).first_name == ANONYMISED


def test_admin_action_refuses_a_superuser_without_membership(client, admin_user, participant):
    client.force_login(admin_user)

    response = post_action(
        client, participant, post="yes", reason="moved_away", confirm="on", follow=True
    )

    assert reload(participant).anonymised_at is None
    assert "Not changed" in response.content.decode()
