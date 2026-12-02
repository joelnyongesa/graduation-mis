"""Kobo payloads on anonymisation, and retention of rejected submissions (ADR 0014, ADR 0017).

Tests first (SPEC.md §2.4): `apps/integrations/kobo/` is Joel-owned. The contract:

- `services.redact_submissions_for_participant(participant) -> int`
  Redacts, in processed submissions only:
  * the enrolment submission(s) that created the participant (record_type "participant",
    record_id = participant.pk): every mapped PERSONAL_FIELDS value becomes REDACTED;
  * mentor-visit submissions for visits to a business the participant owns (record_type
    "mentor_visit"): the mapped `notes` value becomes REDACTED.
  Other keys are kept. Returns how many submissions changed (0 on a second call). Logs the
  participant code and the count, never a name.
- `services.purge_rejected_submissions(*, older_than_days, now=None) -> int`
  Deletes rejected submissions received (created_at) more than `older_than_days` days before `now`.
  Never touches received or processed ones. Returns how many were deleted.
- Management command `purge_rejected_submissions [--days N]` (default 90, N >= 1).
"""

import datetime as dt
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.integrations.kobo.fields import REDACTED
from apps.integrations.kobo.models import RawSubmission, Source, SubmissionStatus
from apps.integrations.kobo.services import (
    purge_rejected_submissions,
    redact_submissions_for_participant,
)
from apps.monitoring.models import MentorVisit
from apps.participants.models import Participant

pytestmark = pytest.mark.django_db

PERSONAL_KEYS = (
    "participant/first_name",
    "participant/last_name",
    "participant/national_id",
    "participant/phone",
)


def _enrol(form, uuid=None):
    payload = dict(form.payload)
    if uuid:
        payload["_uuid"] = uuid
        payload["meta/instanceID"] = f"uuid:{uuid}"
    response = form.post(payload)
    assert response.status_code == 201, response.json()
    submission = RawSubmission.objects.get(submission_uuid=payload["_uuid"])
    return Participant.objects.get(pk=response.json()["record"]["id"]), submission


def _restore(submission, original):
    """Put personal values back, as in a payload stored before redaction-on-processing existed."""
    submission.payload = dict(original)
    submission.save()


# --- redaction on anonymisation


def test_redacts_personal_values_in_the_participants_enrolment_payload(enrolment_form):
    participant, submission = _enrol(enrolment_form)
    _restore(submission, enrolment_form.payload)

    changed = redact_submissions_for_participant(participant)

    submission.refresh_from_db()
    assert changed == 1
    for key in PERSONAL_KEYS:
        assert submission.payload[key] == REDACTED
    assert submission.payload["household/size"] == enrolment_form.payload["household/size"]


def test_redacts_notes_of_visits_to_the_participants_businesses(mentor_visit_form):
    response = mentor_visit_form.post()
    assert response.status_code == 201, response.json()
    visit = MentorVisit.objects.get(pk=response.json()["record"]["id"])
    owner = visit.business.owners.get()

    changed = redact_submissions_for_participant(owner)

    submission = RawSubmission.objects.get()
    assert changed == 1
    assert submission.payload["visit/notes"] == REDACTED
    assert submission.payload["visit/date"] == mentor_visit_form.payload["visit/date"]


def test_leaves_other_participants_payloads_alone(enrolment_form):
    first, _ = _enrol(enrolment_form, uuid="11111111-1111-4111-8111-111111111111")
    _, other = _enrol(enrolment_form, uuid="22222222-2222-4222-8222-222222222222")
    _restore(other, enrolment_form.payload)

    redact_submissions_for_participant(first)

    other.refresh_from_db()
    first_name = enrolment_form.payload["participant/first_name"]
    assert other.payload["participant/first_name"] == first_name


def test_leaves_unprocessed_submissions_alone(enrolment_form):
    participant, _ = _enrol(enrolment_form)
    rejected = RawSubmission.objects.create(
        source=Source.KOBO,
        form_slug=enrolment_form.mapping.form_slug,
        mapping=enrolment_form.mapping,
        submission_uuid="33333333-3333-4333-8333-333333333333",
        payload=dict(enrolment_form.payload),
        status=SubmissionStatus.REJECTED,
    )

    redact_submissions_for_participant(participant)

    rejected.refresh_from_db()
    assert rejected.payload == enrolment_form.payload


def test_a_second_call_changes_nothing(enrolment_form):
    participant, submission = _enrol(enrolment_form)
    _restore(submission, enrolment_form.payload)
    redact_submissions_for_participant(participant)

    assert redact_submissions_for_participant(participant) == 0


def test_logs_the_code_and_count_but_no_name(enrolment_form, caplog):
    participant, submission = _enrol(enrolment_form)
    _restore(submission, enrolment_form.payload)
    caplog.clear()

    with caplog.at_level("INFO", logger="apps.integrations.kobo"):
        redact_submissions_for_participant(participant)

    text = caplog.text
    assert participant.code in text
    assert enrolment_form.payload["participant/first_name"] not in text
    assert enrolment_form.payload["participant/national_id"] not in text


# --- retention of rejected submissions


def _submission(mapping, status, age_days, uuid):
    submission = RawSubmission.objects.create(
        source=Source.KOBO,
        form_slug=mapping.form_slug,
        mapping=mapping,
        submission_uuid=uuid,
        payload={"_uuid": uuid},
        status=status,
    )
    received = timezone.now() - dt.timedelta(days=age_days)
    RawSubmission.objects.filter(pk=submission.pk).update(created_at=received)
    return submission


@pytest.fixture
def aged(survey_form):
    mapping = survey_form.mapping
    return {
        "old_rejected": _submission(mapping, SubmissionStatus.REJECTED, 91, "u-old-rejected"),
        "new_rejected": _submission(mapping, SubmissionStatus.REJECTED, 89, "u-new-rejected"),
        "old_processed": _submission(mapping, SubmissionStatus.PROCESSED, 400, "u-old-processed"),
        "old_received": _submission(mapping, SubmissionStatus.RECEIVED, 400, "u-old-received"),
    }


def _left():
    return set(RawSubmission.objects.values_list("submission_uuid", flat=True))


def test_purge_deletes_only_rejected_submissions_older_than_the_limit(aged):
    deleted = purge_rejected_submissions(older_than_days=90)

    assert deleted == 1
    assert _left() == {"u-new-rejected", "u-old-processed", "u-old-received"}


def test_purge_uses_the_given_limit(aged):
    assert purge_rejected_submissions(older_than_days=30) == 2
    assert "u-new-rejected" not in _left()


def test_purge_command_defaults_to_90_days_and_reports_the_count(aged):
    out = StringIO()

    call_command("purge_rejected_submissions", stdout=out)

    assert "1" in out.getvalue()
    assert "u-old-rejected" not in _left()
    assert "u-new-rejected" in _left()


def test_purge_command_accepts_days(aged):
    call_command("purge_rejected_submissions", "--days", "30", stdout=StringIO())

    assert {"u-old-rejected", "u-new-rejected"}.isdisjoint(_left())


@pytest.mark.parametrize("days", ["0", "-5"])
def test_purge_command_refuses_a_limit_below_one_day(aged, days):
    with pytest.raises(CommandError):
        call_command("purge_rejected_submissions", "--days", days, stdout=StringIO())


def test_purge_output_holds_no_payload_values(aged):
    aged["old_rejected"].payload = {"participant/first_name": "Zawadi"}
    aged["old_rejected"].save()
    out = StringIO()

    call_command("purge_rejected_submissions", stdout=out)

    assert "Zawadi" not in out.getvalue()
