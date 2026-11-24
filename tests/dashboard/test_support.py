"""Raw submissions support page (wireframes 11, M12)."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Role
from apps.integrations.kobo.models import RawSubmission, SubmissionStatus, Target
from apps.integrations.kobo.services import ingest
from tests.factories import HouseholdFactory
from tests.integrations.kobo.conftest import load_payload, make_form

ADMIN, ME, MENTOR, VIEWER = (
    Role.PROGRAMME_ADMIN,
    Role.ME_OFFICER,
    Role.FIELD_MENTOR,
    Role.GOVERNMENT_VIEWER,
)
PERSONAL = ["Synthetica", "Placeholderson", "99887766", "+254700000999"]


def url(world, **query):
    base = reverse("dashboard:submissions", args=[world.programme.code])
    if query:
        base += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return base


@pytest.fixture
def support(world):
    enrol = make_form(world.programme, Target.HOUSEHOLD_ENROLMENT)
    survey = make_form(world.programme, Target.OUTCOME_SURVEY)

    def stored(form, uuid, status, **extra):
        return RawSubmission.objects.create(
            source="kobo",
            form_slug=form.mapping.form_slug,
            mapping=form.mapping,
            submission_uuid=uuid,
            payload=extra.pop("payload", {"_uuid": uuid}),
            status=status,
            **extra,
        )

    rejected = stored(
        enrol,
        "a41f6e2b-0000-0000-0000-00000000c902",
        SubmissionStatus.REJECTED,
        payload=load_payload(Target.HOUSEHOLD_ENROLMENT),
        error_detail={"area_code": ["No area of this programme has this code."]},
    )
    processed = stored(survey, "processed-1", SubmissionStatus.PROCESSED, duplicate_count=3)
    received = stored(survey, "received-1", SubmissionStatus.RECEIVED)
    old = stored(survey, "old-1", SubmissionStatus.PROCESSED, duplicate_count=5)
    RawSubmission.objects.filter(pk=old.pk).update(
        created_at=timezone.now() - dt.timedelta(days=10)
    )
    return world, enrol, survey, rejected, processed, received


@pytest.mark.parametrize("role", [ME, MENTOR, VIEWER])
def test_only_programme_admins_open_the_support_page(support, role):
    world = support[0]

    assert world.client(role).get(url(world)).status_code == 403


@pytest.mark.parametrize("role", [ME, MENTOR, VIEWER])
def test_only_programme_admins_can_reprocess(support, role):
    world, *_, rejected, _, _ = support

    response = world.client(role).post(url(world), {"submission": str(rejected.pk)})

    assert response.status_code == 403


def test_summary_counts_the_last_seven_days_including_duplicates(support):
    world = support[0]

    response = world.client(ADMIN).get(url(world))

    summary = response.context["summary"]
    assert (summary.processed, summary.duplicate, summary.rejected, summary.received) == (
        1,
        3,
        1,
        1,
    )
    assert "Support · Programme Admin only" in response.content.decode()


def test_status_and_form_filters(support):
    world, enrol, survey, rejected, processed, received = support
    client = world.client(ADMIN)

    rejected_only = client.get(url(world, status="rejected")).context["page"]
    duplicates = client.get(url(world, status="duplicate")).context["page"]
    survey_only = client.get(url(world, form=survey.mapping.form_slug)).context["page"]

    assert [s.pk for s in rejected_only] == [rejected.pk]
    assert {s.pk for s in duplicates} >= {processed.pk}
    assert rejected.pk not in {s.pk for s in duplicates}
    assert rejected.pk not in {s.pk for s in survey_only}


def test_detail_shows_errors_and_hides_personal_values(support):
    world, enrol, _, rejected, _, _ = support

    body = world.client(ADMIN).get(url(world, submission=rejected.pk)).content.decode()

    assert "validation_error" in body
    assert "No area of this programme has this code." in body
    assert "[hidden]" in body
    assert "household/size" in body
    for value in PERSONAL:
        assert value not in body
    assert "a41f…c902" in body
    assert f"reprocess_submissions --status rejected --form {enrol.mapping.form_slug}" in body
    assert reverse("admin:kobo_formmapping_change", args=[enrol.mapping.pk]) in body


def test_first_submission_is_shown_when_none_is_picked(support):
    world = support[0]

    response = world.client(ADMIN).get(url(world))

    assert response.context["detail"] is not None


def test_htmx_row_pick_returns_only_the_detail_panel(support):
    world, *_, rejected, _, _ = support

    response = world.client(ADMIN).get(
        url(world, submission=rejected.pk), HTTP_HX_REQUEST="true", HTTP_HX_TARGET="sup-detail"
    )

    body = response.content.decode()
    assert 'id="sup-detail"' in body
    assert "<html" not in body


def test_reprocess_processes_a_fixed_submission(support):
    world, _, survey, *_ = support
    payload = dict(survey.payload)
    payload["_uuid"] = "fix-me-later"
    payload["survey/household_code"] = "NOT-YET-HERE"
    result = ingest(survey.mapping, payload)
    assert result.status == SubmissionStatus.REJECTED
    HouseholdFactory(programme=world.programme, code="NOT-YET-HERE")

    response = world.client(ADMIN).post(url(world), {"submission": str(result.submission.pk)})

    result.submission.refresh_from_db()
    assert result.submission.status == SubmissionStatus.PROCESSED
    assert "reprocessed=1" in response["Location"]
    assert "Reprocessed." in world.client(ADMIN).get(response["Location"]).content.decode()


@pytest.mark.parametrize("value", ["junk", "00000000-0000-0000-0000-000000000000"])
def test_reprocess_with_a_bad_id_is_404(support, value):
    world = support[0]

    assert world.client(ADMIN).post(url(world), {"submission": value}).status_code == 404


def test_processed_submissions_cannot_be_reprocessed(support):
    world, *_, processed, _ = support

    response = world.client(ADMIN).post(url(world), {"submission": str(processed.pk)})

    assert response.status_code == 404


def test_unknown_submission_in_the_url_is_404(support):
    world = support[0]

    response = world.client(ADMIN).get(
        url(world, submission="00000000-0000-0000-0000-000000000000")
    )

    assert response.status_code == 404


def test_list_query_count_is_bounded(support, django_assert_max_num_queries):
    world, _, survey, *_ = support
    for i in range(10):
        RawSubmission.objects.create(
            source="kobo",
            form_slug=survey.mapping.form_slug,
            mapping=survey.mapping,
            submission_uuid=f"bulk-{i}",
            payload={},
            status=SubmissionStatus.PROCESSED,
        )
    client = world.client(ADMIN)

    with django_assert_max_num_queries(20):
        assert client.get(url(world)).status_code == 200
