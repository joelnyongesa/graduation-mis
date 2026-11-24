"""POST /api/v1/integrations/kobo/<form_slug>/ (SPEC.md §10.1, §11.3, ADR 0014)."""

import json
import logging

import pytest
from rest_framework.test import APIClient

from apps.core.models import ProgrammeMembership
from apps.core.services import set_membership_areas
from apps.integrations.kobo.models import RawSubmission, SubmissionStatus, Target
from apps.livelihoods.models import Business
from apps.monitoring.models import MentorVisit, OutcomeSurvey, SurveyRound
from apps.participants.models import (
    ConsentRecord,
    Household,
    Participant,
    ParticipantIdentity,
)
from tests.factories import AdminAreaFactory
from tests.integrations.kobo.conftest import make_form

PERSONAL_VALUES = ["Synthetica", "Placeholderson", "99887766", "+254700000999"]


def counts():
    return (
        Household.objects.count(),
        Participant.objects.count(),
        MentorVisit.objects.count(),
        OutcomeSurvey.objects.count(),
    )


# --- valid submissions


def test_valid_enrolment_creates_household_participant_identity_and_consent(enrolment_form):
    households_before = Household.objects.count()

    response = enrolment_form.post()

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "processed"
    participant = Participant.objects.get(pk=body["record"]["id"])
    assert body["record"]["type"] == "participant"
    assert participant.household.programme == enrolment_form.mapping.programme
    assert participant.household.size == 5
    assert participant.year_of_birth == 1988
    assert Household.objects.count() == households_before + 1
    assert ParticipantIdentity.objects.get(participant=participant).national_id == "99887766"
    consent = ConsentRecord.objects.get(participant=participant)
    assert consent.obtained_by.email == "enumerator@example.org"
    assert consent.method == "verbal_recorded"


def test_eligibility_answers_follow_the_programmes_own_questions(enrolment_form):
    response = enrolment_form.post()

    participant = Participant.objects.get(pk=response.json()["record"]["id"])
    answers = participant.household.eligibility_answers
    questions = enrolment_form.mapping.programme.eligibility_questions["questions"]
    assert set(answers) == {q["key"] for q in questions}
    assert answers["meals_per_day"] == "one"  # choice values pass through
    assert all(isinstance(answers[q["key"]], bool) for q in questions if q["type"] == "boolean")


def test_processed_enrolment_payload_no_longer_holds_personal_data(enrolment_form):
    enrolment_form.post()

    stored = RawSubmission.objects.get()
    assert stored.status == SubmissionStatus.PROCESSED
    assert stored.processed_at is not None
    for value in PERSONAL_VALUES:
        assert value not in json.dumps(stored.payload)
    assert stored.payload["participant/first_name"] == "[redacted]"
    assert stored.payload["household/size"] == "5"  # non-personal values are kept


def test_valid_mentor_visit_creates_a_visit(mentor_visit_form):
    response = mentor_visit_form.post()

    assert response.status_code == 201
    visit = MentorVisit.objects.get(pk=response.json()["record"]["id"])
    assert visit.business == Business.objects.get(
        code=mentor_visit_form.payload["visit/business_code"]
    )
    assert visit.mentor.email == "mentor@example.org"
    assert visit.checklist == {
        "business_open": True,
        "records_kept": False,
        "stock_adequate": True,
        "savings_this_week": True,
        "separate_cash_box": False,
    }
    assert visit.notes == "Stock looked good."


def test_valid_outcome_survey_creates_a_survey(survey_form):
    response = survey_form.post()

    assert response.status_code == 201
    survey = OutcomeSurvey.objects.get(pk=response.json()["record"]["id"])
    assert survey.round == SurveyRound.MIDLINE
    assert str(survey.monthly_income) == "4200.50"
    assert survey.food_secure is True
    assert survey.children_in_school is None  # empty answer = not applicable


def test_optional_fields_may_be_missing_from_the_payload(survey_form):
    del survey_form.payload["survey/children_in_school"]

    assert survey_form.post().status_code == 201


# --- idempotency


def test_duplicate_post_returns_200_and_creates_nothing(enrolment_form):
    first = enrolment_form.post()
    before = counts()

    second = enrolment_form.post()

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["status"] == "duplicate"
    assert counts() == before
    assert RawSubmission.objects.count() == 1


def test_duplicates_are_counted_on_the_first_copy(survey_form):
    survey_form.post()
    survey_form.post()
    survey_form.post()

    stored = RawSubmission.objects.get()
    assert stored.duplicate_count == 2
    assert stored.last_duplicate_at is not None


def test_kobo_visits_are_marked_as_coming_from_kobo(mentor_visit_form):
    response = mentor_visit_form.post()

    assert MentorVisit.objects.get(pk=response.json()["record"]["id"]).source == "kobo"


def test_duplicate_of_a_rejected_submission_is_still_a_duplicate(survey_form):
    survey_form.payload["survey/round"] = "not-a-round"
    assert survey_form.post().status_code == 422

    response = survey_form.post()

    assert response.status_code == 200
    assert response.json()["status"] == "duplicate"
    assert RawSubmission.objects.get().status == SubmissionStatus.REJECTED


def test_uuid_falls_back_to_meta_instance_id(survey_form):
    del survey_form.payload["_uuid"]
    survey_form.payload["meta/instanceID"] = "uuid:abc-123"

    assert survey_form.post().status_code == 201
    assert RawSubmission.objects.get().submission_uuid == "abc-123"

    survey_form.payload["_uuid"] = "abc-123"
    assert survey_form.post().json()["status"] == "duplicate"


def test_same_uuid_on_another_form_is_a_duplicate(programme, survey_form):
    other = make_form(programme, Target.OUTCOME_SURVEY, slug="survey-copy")
    survey_form.post()

    response = other.post(survey_form.payload)

    assert response.json()["status"] == "duplicate"


# --- authentication and routing


def test_wrong_token_gets_401_and_stores_nothing(survey_form):
    response = survey_form.post(token="not-the-token")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_failed"
    assert RawSubmission.objects.count() == 0


def test_missing_token_gets_401(survey_form):
    response = APIClient().post(survey_form.url, survey_form.payload, format="json")

    assert response.status_code == 401
    assert RawSubmission.objects.count() == 0


def test_token_of_another_form_is_refused(programme, survey_form, mentor_visit_form):
    response = survey_form.post(token=mentor_visit_form.token)

    assert response.status_code == 401


def test_unknown_form_gets_404_and_stores_nothing(survey_form):
    url = survey_form.url.replace(survey_form.mapping.form_slug, "no-such-form")

    response = APIClient().post(
        url, survey_form.payload, format="json", HTTP_X_INGEST_TOKEN=survey_form.token
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert RawSubmission.objects.count() == 0


def test_inactive_form_gets_404(survey_form):
    survey_form.mapping.is_active = False
    survey_form.mapping.save()

    assert survey_form.post().status_code == 404


def test_empty_token_is_refused(survey_form):
    response = survey_form.post(token="")

    assert response.status_code == 401


def test_get_is_not_allowed(survey_form):
    response = APIClient().get(survey_form.url, HTTP_X_INGEST_TOKEN=survey_form.token)

    assert response.status_code == 405


# --- malformed payloads


def test_invalid_json_gets_400_and_stores_nothing(survey_form):
    response = APIClient().post(
        survey_form.url,
        data="{not json",
        content_type="application/json",
        HTTP_X_INGEST_TOKEN=survey_form.token,
    )

    assert response.status_code == 400
    assert RawSubmission.objects.count() == 0


def test_json_that_is_not_an_object_gets_400(survey_form):
    response = survey_form.post(["a", "list"])

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
    assert RawSubmission.objects.count() == 0


def test_payload_without_uuid_is_stored_and_rejected(survey_form):
    del survey_form.payload["_uuid"]
    del survey_form.payload["meta/instanceID"]

    response = survey_form.post()

    assert response.status_code == 422
    stored = RawSubmission.objects.get()
    assert stored.submission_uuid is None
    assert stored.status == SubmissionStatus.REJECTED
    assert "submission_uuid" in stored.error_detail


def test_missing_required_field_is_rejected_with_details(enrolment_form):
    del enrolment_form.payload["participant/first_name"]
    before = counts()

    response = enrolment_form.post()

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "first_name" in error["details"]
    assert counts() == before
    stored = RawSubmission.objects.get()
    assert stored.status == SubmissionStatus.REJECTED
    assert "first_name" in stored.error_detail


@pytest.mark.parametrize(
    ("key", "value", "field"),
    [
        ("survey/date", "15/06/2026", "conducted_on"),
        ("survey/monthly_income", "lots", "monthly_income"),
        ("survey/food_secure", "maybe", "food_secure"),
        ("survey/round", "final", "round"),
        ("survey/household_code", "NOPE-2026-000001", "household_code"),
    ],
)
def test_bad_values_are_rejected_with_the_field_named(survey_form, key, value, field):
    survey_form.payload[key] = value

    response = survey_form.post()

    assert response.status_code == 422
    assert field in response.json()["error"]["details"]
    assert OutcomeSurvey.objects.count() == 0


def test_unknown_area_or_cohort_is_rejected(enrolment_form):
    enrolment_form.payload["household/area_code"] = "NO-SUCH-AREA"
    enrolment_form.payload["household/cohort"] = "No such cohort"

    details = enrolment_form.post().json()["error"]["details"]

    assert "area_code" in details
    assert "cohort_name" in details


def test_area_of_another_programme_is_rejected(enrolment_form):
    foreign = AdminAreaFactory()  # another programme
    enrolment_form.payload["household/area_code"] = foreign.code

    assert enrolment_form.post().status_code == 422


def test_actor_must_be_a_member_of_the_programme(enrolment_form):
    enrolment_form.payload["_submitted_by"] = "stranger@example.org"

    response = enrolment_form.post()

    assert response.status_code == 422
    assert "actor_email" in response.json()["error"]["details"]


def test_service_rules_still_apply(mentor_visit_form):
    membership = ProgrammeMembership.objects.get(user__email="mentor@example.org")
    set_membership_areas(membership, [AdminAreaFactory(programme=membership.programme)])

    response = mentor_visit_form.post()

    assert response.status_code == 422  # the business is outside the mentor's areas
    assert MentorVisit.objects.count() == 0


def test_rejection_rolls_back_work_already_done(enrolment_form):
    """The household is created before the participant; a bad participant undoes both."""
    enrolment_form.payload["participant/year_of_birth"] = "2999"
    before = counts()

    assert enrolment_form.post().status_code == 422
    assert counts() == before


# --- data protection


def test_logs_and_responses_carry_no_personal_data(enrolment_form, caplog):
    caplog.set_level(logging.DEBUG)

    response = enrolment_form.post()
    enrolment_form.payload["_uuid"] = "another-uuid"
    enrolment_form.payload["participant/year_of_birth"] = "2999"
    rejected = enrolment_form.post()

    text = caplog.text + response.content.decode() + rejected.content.decode()
    for value in PERSONAL_VALUES:
        assert value not in text
    assert "kobo" in caplog.text.lower()
