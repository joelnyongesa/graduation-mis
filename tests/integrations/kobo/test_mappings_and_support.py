"""Form mappings, tokens, reprocessing and the support admin (SPEC.md §10.1, ADR 0014)."""

import io

import pytest
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import IntegrityError

from apps.integrations.kobo.models import FormMapping, RawSubmission, SubmissionStatus, Target
from apps.integrations.kobo.services import reprocess_submission
from apps.monitoring.models import OutcomeSurvey
from apps.participants.models import Participant
from tests.factories import AdminAreaFactory, HouseholdFactory, ProgrammeFactory
from tests.integrations.kobo.conftest import field_map_for, make_form

# --- model constraints


def test_submission_uuid_is_unique_per_source(db):
    RawSubmission.objects.create(source="kobo", form_slug="f", submission_uuid="u1", payload={})

    with pytest.raises(IntegrityError):
        RawSubmission.objects.create(source="kobo", form_slug="g", submission_uuid="u1", payload={})


def test_many_submissions_without_uuid_may_be_stored(db):
    RawSubmission.objects.create(source="kobo", form_slug="f", submission_uuid=None, payload={})
    RawSubmission.objects.create(source="kobo", form_slug="f", submission_uuid=None, payload={})

    assert RawSubmission.objects.count() == 2


def test_submission_status_must_be_known(db):
    with pytest.raises(IntegrityError):
        RawSubmission.objects.create(
            source="kobo", form_slug="f", submission_uuid="u", payload={}, status="lost"
        )


def test_form_slug_is_unique(programme):
    make_form(programme, Target.OUTCOME_SURVEY, slug="survey")

    with pytest.raises(IntegrityError):
        FormMapping.objects.create(
            programme=ProgrammeFactory(),
            form_slug="survey",
            target=Target.OUTCOME_SURVEY,
            field_map=field_map_for(programme, Target.OUTCOME_SURVEY),
        )


# --- field map validation


def test_field_map_must_map_every_required_field(programme):
    field_map = field_map_for(programme, Target.OUTCOME_SURVEY)
    del field_map["conducted_on"]
    mapping = FormMapping(
        programme=programme, form_slug="s", target=Target.OUTCOME_SURVEY, field_map=field_map
    )

    with pytest.raises(ValidationError) as error:
        mapping.full_clean()

    assert "conducted_on" in str(error.value)


def test_field_map_rejects_unknown_fields(programme):
    field_map = {**field_map_for(programme, Target.OUTCOME_SURVEY), "salary": "x/salary"}
    mapping = FormMapping(
        programme=programme, form_slug="s", target=Target.OUTCOME_SURVEY, field_map=field_map
    )

    with pytest.raises(ValidationError) as error:
        mapping.full_clean()

    assert "salary" in str(error.value)


def test_enrolment_field_map_follows_the_programmes_questions(programme):
    other_questions = {"no_livestock", "no_farmland"} - {
        q["key"] for q in programme.eligibility_questions["questions"]
    }
    field_map = field_map_for(programme, Target.HOUSEHOLD_ENROLMENT)
    field_map[f"eligibility.{other_questions.pop()}"] = "eligibility/x"
    mapping = FormMapping(
        programme=programme,
        form_slug="e",
        target=Target.HOUSEHOLD_ENROLMENT,
        field_map=field_map,
    )

    with pytest.raises(ValidationError):
        mapping.full_clean()


def test_field_map_values_must_be_payload_keys(programme):
    field_map = {**field_map_for(programme, Target.OUTCOME_SURVEY), "round": ""}
    mapping = FormMapping(
        programme=programme, form_slug="s", target=Target.OUTCOME_SURVEY, field_map=field_map
    )

    with pytest.raises(ValidationError):
        mapping.full_clean()


def test_valid_field_maps_pass_for_every_target(programme):
    for target in Target:
        FormMapping(
            programme=programme,
            form_slug=f"ok-{target}",
            target=target,
            field_map=field_map_for(programme, target),
        ).full_clean(exclude=["token_hash"])


# --- tokens


def test_only_a_hash_of_the_token_is_stored(programme):
    form = make_form(programme, Target.OUTCOME_SURVEY)

    form.mapping.refresh_from_db()
    assert form.token not in form.mapping.token_hash
    assert len(form.token) >= 40


def test_rotating_the_token_prints_a_new_one_and_retires_the_old(survey_form):
    out = io.StringIO()

    call_command("rotate_ingest_token", "--form", survey_form.mapping.form_slug, stdout=out)

    new_token = out.getvalue().strip().splitlines()[-1]
    assert new_token != survey_form.token
    assert survey_form.post(token=survey_form.token).status_code == 401
    assert survey_form.post(token=new_token).status_code == 201


def test_rotating_an_unknown_form_fails(db):
    with pytest.raises(CommandError):
        call_command("rotate_ingest_token", "--form", "nope", stdout=io.StringIO())


# --- reprocessing


def test_reprocess_command_processes_rejected_submissions_once_fixed(enrolment_form):
    programme = enrolment_form.mapping.programme
    lowest = AdminAreaFactory.lowest_level_in(programme)
    enrolment_form.payload["household/area_code"] = "FIX-ME-LATER"
    assert enrolment_form.post().status_code == 422
    lowest.code = "FIX-ME-LATER"  # support fixes the geography
    lowest.save()
    out = io.StringIO()

    call_command("reprocess_submissions", "--status", "rejected", stdout=out)

    stored = RawSubmission.objects.get()
    assert stored.status == SubmissionStatus.PROCESSED
    assert stored.error_detail == {}
    assert Participant.objects.filter(pk=stored.record_id).exists()
    assert "1 processed" in out.getvalue()


def test_reprocess_keeps_still_invalid_submissions_rejected(survey_form):
    survey_form.payload["survey/round"] = "final"
    survey_form.post()

    call_command("reprocess_submissions", "--status", "rejected", stdout=io.StringIO())

    stored = RawSubmission.objects.get()
    assert stored.status == SubmissionStatus.REJECTED
    assert "round" in stored.error_detail


def test_reprocess_can_be_limited_to_one_form(programme, survey_form):
    other = make_form(programme, Target.OUTCOME_SURVEY, slug="second-survey")
    for form, uuid in [(survey_form, "a"), (other, "b")]:
        form.payload["_uuid"] = uuid
        form.payload["survey/household_code"] = "NOT-YET"
        form.post()
    HouseholdFactory(programme=programme, code="NOT-YET")

    call_command(
        "reprocess_submissions",
        "--status",
        "rejected",
        "--form",
        "second-survey",
        stdout=io.StringIO(),
    )

    statuses = dict(RawSubmission.objects.values_list("form_slug", "status"))
    assert statuses == {
        survey_form.mapping.form_slug: SubmissionStatus.REJECTED,
        "second-survey": SubmissionStatus.PROCESSED,
    }


def test_processed_submissions_are_never_reprocessed(survey_form):
    survey_form.post()
    stored = RawSubmission.objects.get()

    with pytest.raises(ValueError):
        reprocess_submission(stored)
    assert OutcomeSurvey.objects.count() == 1


def test_reprocess_command_refuses_processed_status(db):
    with pytest.raises(CommandError):
        call_command("reprocess_submissions", "--status", "processed", stdout=io.StringIO())


# --- support admin


@pytest.fixture
def superuser_client(client, django_user_model):
    client.force_login(django_user_model.objects.create_superuser("root@example.org", "pw-1234567"))
    return client


def test_submission_admin_lists_status_and_errors_without_payload_values(
    superuser_client, enrolment_form, django_assert_max_num_queries
):
    enrolment_form.payload["participant/year_of_birth"] = "2999"
    enrolment_form.post()
    for i in range(3):
        enrolment_form.payload["_uuid"] = f"extra-{i}"
        enrolment_form.post()

    with django_assert_max_num_queries(10):
        page = superuser_client.get("/admin/kobo/rawsubmission/?status=rejected")
    stored = RawSubmission.objects.first()
    detail = superuser_client.get(f"/admin/kobo/rawsubmission/{stored.pk}/change/")

    assert page.status_code == 200
    assert detail.status_code == 200
    html = page.content.decode() + detail.content.decode()
    assert "rejected" in html.lower()
    for value in ["Synthetica", "Placeholderson", "99887766"]:
        assert value not in html


def test_admin_action_reprocesses_selected_submissions(superuser_client, survey_form):
    survey_form.payload["survey/household_code"] = "LATER-CODE"
    survey_form.post()
    HouseholdFactory(programme=survey_form.mapping.programme, code="LATER-CODE")
    stored = RawSubmission.objects.get()

    superuser_client.post(
        "/admin/kobo/rawsubmission/",
        {"action": "reprocess_selected", "_selected_action": [str(stored.pk)]},
    )

    stored.refresh_from_db()
    assert stored.status == SubmissionStatus.PROCESSED


def test_form_mapping_admin_loads(superuser_client, survey_form):
    assert superuser_client.get("/admin/kobo/formmapping/").status_code == 200
    page = superuser_client.get(f"/admin/kobo/formmapping/{survey_form.mapping.pk}/change/")
    assert page.status_code == 200
    assert survey_form.token not in page.content.decode()


def test_admin_shows_a_new_token_once_on_create_and_on_rotate(superuser_client, programme):
    import json

    from django.contrib.messages import get_messages

    response = superuser_client.post(
        "/admin/kobo/formmapping/add/",
        {
            "programme": str(programme.pk),
            "form_slug": "admin-made",
            "target": Target.OUTCOME_SURVEY,
            "field_map": json.dumps(field_map_for(programme, Target.OUTCOME_SURVEY)),
            "is_active": "on",
        },
    )
    mapping = FormMapping.objects.get(form_slug="admin-made")
    created_messages = [str(m) for m in get_messages(response.wsgi_request)]
    first_hash = mapping.token_hash

    rotate = superuser_client.post(
        "/admin/kobo/formmapping/",
        {"action": "rotate_token", "_selected_action": [str(mapping.pk)]},
    )
    mapping.refresh_from_db()

    assert first_hash
    assert any("Ingest token for admin-made" in m for m in created_messages)
    assert mapping.token_hash != first_hash
    assert rotate.status_code == 302
