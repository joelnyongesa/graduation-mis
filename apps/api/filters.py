"""Query filters for API v1 (SPEC.md §9): `updated_since` everywhere, plus per-resource ones.

`area` matches the area and everything below it. Filters only narrow a queryset that the view
has already limited to the client's programme, so a foreign id simply matches nothing.
"""

from __future__ import annotations

from typing import Any

import django_filters
from django.db.models import Model, QuerySet

from apps.core.models import AdminArea
from apps.core.selectors import area_subtree_q
from apps.livelihoods.models import Business, BusinessStatus, Disbursement, SavingsGroup
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey, SurveyRound
from apps.participants.models import Cohort, Household, Participant, ParticipantStatus


class UpdatedSinceFilterSet(django_filters.FilterSet):
    """`updated_since`: ISO 8601 date-time; returns rows changed at or after it."""

    updated_since = django_filters.IsoDateTimeFilter(field_name="updated_at", lookup_expr="gte")


def _subtree(field: str) -> Any:
    def apply(queryset: QuerySet[Model], name: str, value: Any) -> QuerySet[Model]:
        if value is None:
            return queryset
        return queryset.filter(area_subtree_q(AdminArea.objects.filter(pk=value), field=field))

    return apply


class AreaFilterSet(UpdatedSinceFilterSet):
    parent = django_filters.UUIDFilter(field_name="parent_id")
    level = django_filters.NumberFilter(field_name="level")

    class Meta:
        model = AdminArea
        fields: list[str] = []


class CohortFilterSet(UpdatedSinceFilterSet):
    class Meta:
        model = Cohort
        fields: list[str] = []


class HouseholdFilterSet(UpdatedSinceFilterSet):
    area = django_filters.UUIDFilter(method=_subtree("area"))

    class Meta:
        model = Household
        fields: list[str] = []


class ParticipantFilterSet(UpdatedSinceFilterSet):
    cohort = django_filters.UUIDFilter(field_name="cohort_id")
    area = django_filters.UUIDFilter(method=_subtree("household__area"))
    status = django_filters.ChoiceFilter(choices=ParticipantStatus.choices)

    class Meta:
        model = Participant
        fields: list[str] = []


class BusinessFilterSet(UpdatedSinceFilterSet):
    status = django_filters.ChoiceFilter(choices=BusinessStatus.choices)

    class Meta:
        model = Business
        fields: list[str] = []


class SavingsGroupFilterSet(UpdatedSinceFilterSet):
    area = django_filters.UUIDFilter(method=_subtree("area"))

    class Meta:
        model = SavingsGroup
        fields: list[str] = []


class DisbursementFilterSet(UpdatedSinceFilterSet):
    business = django_filters.UUIDFilter(field_name="business_id")

    class Meta:
        model = Disbursement
        fields: list[str] = []


class MentorVisitFilterSet(UpdatedSinceFilterSet):
    business = django_filters.UUIDFilter(field_name="business_id")

    class Meta:
        model = MentorVisit
        fields: list[str] = []


class SurveyFilterSet(UpdatedSinceFilterSet):
    round = django_filters.ChoiceFilter(choices=SurveyRound.choices)
    household = django_filters.UUIDFilter(field_name="household_id")

    class Meta:
        model = OutcomeSurvey
        fields: list[str] = []


class GraduationResultFilterSet(UpdatedSinceFilterSet):
    class Meta:
        model = GraduationRecord
        fields: list[str] = []
