"""Fixtures for Kobo ingestion tests (SPEC.md §10.1, ADR 0014)."""

import copy
import json
from dataclasses import dataclass
from pathlib import Path

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.models import Role
from apps.core.services import set_membership_areas
from apps.integrations.kobo.models import FormMapping, Target
from apps.integrations.kobo.services import set_ingest_token
from tests.factories import (
    CohortFactory,
    HouseholdFactory,
    ParticipantFactory,
    ProgrammeMembershipFactory,
)
from tests.livelihoods.factories import BusinessFactory, BusinessOwnerFactory

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "kobo"

COMMON_ENROLMENT_MAP = {
    "actor_email": "_submitted_by",
    "area_code": "household/area_code",
    "household_size": "household/size",
    "cohort_name": "household/cohort",
    "first_name": "participant/first_name",
    "last_name": "participant/last_name",
    "sex": "participant/sex",
    "year_of_birth": "participant/year_of_birth",
    "national_id": "participant/national_id",
    "phone_number": "participant/phone",
    "consent_version": "consent/version",
    "consent_method": "consent/method",
    "consent_obtained_at": "consent/obtained_at",
}

MENTOR_VISIT_MAP = {
    "actor_email": "_submitted_by",
    "business_code": "visit/business_code",
    "visited_on": "visit/date",
    "checklist.business_open": "checklist/business_open",
    "checklist.records_kept": "checklist/records_kept",
    "checklist.stock_adequate": "checklist/stock_adequate",
    "checklist.savings_this_week": "checklist/savings_this_week",
    "checklist.separate_cash_box": "checklist/separate_cash_box",
    "notes": "visit/notes",
}

OUTCOME_SURVEY_MAP = {
    "household_code": "survey/household_code",
    "round": "survey/round",
    "conducted_on": "survey/date",
    "monthly_income": "survey/monthly_income",
    "monthly_savings": "survey/monthly_savings",
    "asset_value": "survey/asset_value",
    "food_secure": "survey/food_secure",
    "children_in_school": "survey/children_in_school",
}


def field_map_for(programme, target):
    """A complete field map for `target`, using the keys in tests/fixtures/kobo/."""
    if target == Target.HOUSEHOLD_ENROLMENT:
        questions = programme.eligibility_questions["questions"]
        eligibility = {f"eligibility.{q['key']}": f"eligibility/{q['key']}" for q in questions}
        return {**COMMON_ENROLMENT_MAP, **eligibility}
    if target == Target.MENTOR_VISIT:
        return dict(MENTOR_VISIT_MAP)
    return dict(OUTCOME_SURVEY_MAP)


def load_payload(target):
    return json.loads((FIXTURES / f"{target}.json").read_text())


@dataclass
class Form:
    mapping: FormMapping
    token: str
    payload: dict[str, object]

    @property
    def url(self):
        return reverse(
            "api:kobo-ingest", kwargs={"version": "v1", "form_slug": self.mapping.form_slug}
        )

    def post(self, payload=None, *, token=None, client=None):
        client = client or APIClient()
        body = self.payload if payload is None else payload
        return client.post(
            self.url,
            data=json.dumps(body),
            content_type="application/json",
            HTTP_X_INGEST_TOKEN=self.token if token is None else token,
        )


def make_form(programme, target, *, slug=None):
    mapping = FormMapping.objects.create(
        programme=programme,
        form_slug=slug or f"{programme.code_prefix.lower()}-{target.replace('_', '-')}",
        target=target,
        field_map=field_map_for(programme, target),
    )
    token = set_ingest_token(mapping)
    return Form(mapping=mapping, token=token, payload=copy.deepcopy(load_payload(target)))


@pytest.fixture
def enrolment_form(programme):
    """An enrolment form whose payload points at a real area and cohort, sent by a member."""
    form = make_form(programme, Target.HOUSEHOLD_ENROLMENT)
    household = HouseholdFactory(programme=programme)  # creates a lowest-level area chain
    cohort = CohortFactory(programme=programme)
    ProgrammeMembershipFactory(
        programme=programme, role=Role.ME_OFFICER, user__email="enumerator@example.org"
    )
    form.payload["household/area_code"] = household.area.code
    form.payload["household/cohort"] = cohort.name
    return form


@pytest.fixture
def mentor_visit_form(programme):
    """A visit form for a business inside the sending mentor's area."""
    form = make_form(programme, Target.MENTOR_VISIT)
    owner = ParticipantFactory(household__programme=programme)
    business = BusinessFactory(programme=programme)
    BusinessOwnerFactory(business=business, participant=owner)
    membership = ProgrammeMembershipFactory(
        programme=programme, role=Role.FIELD_MENTOR, user__email="mentor@example.org"
    )
    set_membership_areas(membership, [owner.household.area])
    form.payload["visit/business_code"] = business.code
    return form


@pytest.fixture
def survey_form(programme):
    form = make_form(programme, Target.OUTCOME_SURVEY)
    household = HouseholdFactory(programme=programme)
    form.payload["survey/household_code"] = household.code
    return form
