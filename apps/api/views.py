"""API v1 viewsets (SPEC.md §9). Thin: access in `access`, reads in `selectors`.

Every viewset is read-only and declares its permission. Programme-scoped resources use
`CanReadApi`, which resolves the programme before any query runs; `get_queryset` then passes that
programme to the resource's selector.
"""

from __future__ import annotations

from django.db.models import Model, QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import viewsets

from apps.core.models import AdminArea, Programme
from apps.livelihoods.models import Business, Disbursement, SavingsGroup
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey
from apps.participants.models import Cohort, Household, Participant

from . import filters, selectors, serializers
from .access import PROGRAMME_PARAM, CanReadApi, IsApiClient, programmes_for_client

PROGRAMME_PARAMETER = OpenApiParameter(
    PROGRAMME_PARAM,
    OpenApiTypes.STR,
    description="Programme code, e.g. KEN-GRAD. Required for signed-in users; "
    "optional for API keys (must then match the key's programme).",
)


class ProgrammeViewSet(viewsets.ReadOnlyModelViewSet[Programme]):
    """Programmes this client may read."""

    permission_classes = [IsApiClient]
    serializer_class = serializers.ProgrammeSerializer
    lookup_field = "code"

    def get_queryset(self) -> QuerySet[Programme]:
        return programmes_for_client(self.request)


@extend_schema_view(
    list=extend_schema(parameters=[PROGRAMME_PARAMETER]),
    retrieve=extend_schema(parameters=[PROGRAMME_PARAMETER]),
)
class ProgrammeScopedViewSet[M: Model](viewsets.ReadOnlyModelViewSet[M]):
    """Base for resources that belong to one programme."""

    permission_classes = [CanReadApi]

    @property
    def programme(self) -> Programme:
        """Set by CanReadApi, which runs before get_queryset."""
        programme: Programme = self.request.programme  # type: ignore[attr-defined]
        return programme

    def get_queryset(self) -> QuerySet[M]:
        raise NotImplementedError


class AreaViewSet(ProgrammeScopedViewSet[AdminArea]):
    """Admin areas (the programme's geography)."""

    queryset = AdminArea.objects.none()  # tells the schema generator the model
    serializer_class = serializers.AreaSerializer
    filterset_class = filters.AreaFilterSet

    def get_queryset(self) -> QuerySet[AdminArea]:
        return selectors.areas_for_api(self.programme)


class CohortViewSet(ProgrammeScopedViewSet[Cohort]):
    """Cohorts."""

    queryset = Cohort.objects.none()  # tells the schema generator the model
    serializer_class = serializers.CohortSerializer
    filterset_class = filters.CohortFilterSet

    def get_queryset(self) -> QuerySet[Cohort]:
        return selectors.cohorts_for_api(self.programme)


class HouseholdViewSet(ProgrammeScopedViewSet[Household]):
    """Households."""

    queryset = Household.objects.none()  # tells the schema generator the model
    serializer_class = serializers.HouseholdSerializer
    filterset_class = filters.HouseholdFilterSet

    def get_queryset(self) -> QuerySet[Household]:
        return selectors.households_for_api(self.programme)


class ParticipantViewSet(ProgrammeScopedViewSet[Participant]):
    """Participants, by code. No names or identity fields."""

    queryset = Participant.objects.none()  # tells the schema generator the model
    serializer_class = serializers.ParticipantSerializer
    filterset_class = filters.ParticipantFilterSet

    def get_queryset(self) -> QuerySet[Participant]:
        return selectors.participants_for_api(self.programme)


class BusinessViewSet(ProgrammeScopedViewSet[Business]):
    """Businesses, with owner participant ids."""

    queryset = Business.objects.none()  # tells the schema generator the model
    serializer_class = serializers.BusinessSerializer
    filterset_class = filters.BusinessFilterSet

    def get_queryset(self) -> QuerySet[Business]:
        return selectors.businesses_for_api(self.programme)


class SavingsGroupViewSet(ProgrammeScopedViewSet[SavingsGroup]):
    """Business Savings Groups."""

    queryset = SavingsGroup.objects.none()  # tells the schema generator the model
    serializer_class = serializers.SavingsGroupSerializer
    filterset_class = filters.SavingsGroupFilterSet

    def get_queryset(self) -> QuerySet[SavingsGroup]:
        return selectors.savings_groups_for_api(self.programme)


class DisbursementViewSet(ProgrammeScopedViewSet[Disbursement]):
    """Seed-capital disbursements (tranches)."""

    queryset = Disbursement.objects.none()  # tells the schema generator the model
    serializer_class = serializers.DisbursementSerializer
    filterset_class = filters.DisbursementFilterSet

    def get_queryset(self) -> QuerySet[Disbursement]:
        return selectors.disbursements_for_api(self.programme)


class MentorVisitViewSet(ProgrammeScopedViewSet[MentorVisit]):
    """Mentor visits. Notes are not exposed."""

    queryset = MentorVisit.objects.none()  # tells the schema generator the model
    serializer_class = serializers.MentorVisitSerializer
    filterset_class = filters.MentorVisitFilterSet

    def get_queryset(self) -> QuerySet[MentorVisit]:
        return selectors.mentor_visits_for_api(self.programme)


class SurveyViewSet(ProgrammeScopedViewSet[OutcomeSurvey]):
    """Outcome surveys (baseline, midline, endline)."""

    queryset = OutcomeSurvey.objects.none()  # tells the schema generator the model
    serializer_class = serializers.SurveySerializer
    filterset_class = filters.SurveyFilterSet

    def get_queryset(self) -> QuerySet[OutcomeSurvey]:
        return selectors.surveys_for_api(self.programme)


class GraduationResultViewSet(ProgrammeScopedViewSet[GraduationRecord]):
    """Graduations, with the evaluation snapshot taken at graduation."""

    queryset = GraduationRecord.objects.none()  # tells the schema generator the model
    serializer_class = serializers.GraduationResultSerializer
    filterset_class = filters.GraduationResultFilterSet

    def get_queryset(self) -> QuerySet[GraduationRecord]:
        return selectors.graduation_results_for_api(self.programme)
