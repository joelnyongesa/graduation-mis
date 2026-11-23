"""Read-only serializers for API v1 (SPEC.md §9, ADR 0013).

Fields are listed explicitly; nothing uses `__all__`, so a new model field never leaks by
accident. Never included: participant names, national ID, phone number (§7, §8), household
eligibility answers and mentor-visit notes (free text that may hold personal data). Related
records appear as UUIDs, plus codes where people need them.
"""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from apps.core.models import AdminArea, Programme
from apps.livelihoods.models import Business, Disbursement, SavingsGroup
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey
from apps.participants.models import Cohort, Household, Participant


class ProgrammeSerializer(serializers.ModelSerializer[Programme]):
    class Meta:
        model = Programme
        fields = [
            "id",
            "code",
            "name",
            "country_code",
            "currency",
            "timezone",
            "admin_level_names",
            "updated_at",
        ]


class AreaSerializer(serializers.ModelSerializer[AdminArea]):
    class Meta:
        model = AdminArea
        fields = ["id", "code", "name", "level", "parent", "updated_at"]


class CohortSerializer(serializers.ModelSerializer[Cohort]):
    class Meta:
        model = Cohort
        fields = ["id", "name", "start_date", "end_date", "updated_at"]


class HouseholdSerializer(serializers.ModelSerializer[Household]):
    class Meta:
        model = Household
        fields = ["id", "code", "area", "size", "eligibility_score", "updated_at"]


class ParticipantSerializer(serializers.ModelSerializer[Participant]):
    """No names and no identity fields, ever (§7: API clients may not view names)."""

    class Meta:
        model = Participant
        fields = [
            "id",
            "code",
            "household",
            "cohort",
            "sex",
            "year_of_birth",
            "status",
            "exit_reason",
            "anonymised_at",
            "updated_at",
        ]


class BusinessSerializer(serializers.ModelSerializer[Business]):
    owners = serializers.SerializerMethodField()

    class Meta:
        model = Business
        fields = ["id", "code", "name", "type", "start_date", "status", "owners", "updated_at"]

    def get_owners(self, business: Business) -> list[str]:
        # Reads the prefetched owners; sorting in Python keeps it to the prefetch query.
        return sorted(str(owner.pk) for owner in business.owners.all())


class SavingsGroupSerializer(serializers.ModelSerializer[SavingsGroup]):
    class Meta:
        model = SavingsGroup
        fields = ["id", "code", "name", "area", "formed_on", "updated_at"]


class DisbursementSerializer(serializers.ModelSerializer[Disbursement]):
    class Meta:
        model = Disbursement
        fields = [
            "id",
            "business",
            "tranche_number",
            "amount",
            "disbursed_on",
            "recorded_by",
            "updated_at",
        ]


class MentorVisitSerializer(serializers.ModelSerializer[MentorVisit]):
    """Notes are left out: free text may name people (ADR 0013)."""

    class Meta:
        model = MentorVisit
        fields = ["id", "business", "mentor", "visited_on", "checklist", "updated_at"]


class SurveySerializer(serializers.ModelSerializer[OutcomeSurvey]):
    class Meta:
        model = OutcomeSurvey
        fields = [
            "id",
            "household",
            "round",
            "conducted_on",
            "monthly_income",
            "monthly_savings",
            "asset_value",
            "food_secure",
            "children_in_school",
            "updated_at",
        ]


class GraduationResultSerializer(serializers.ModelSerializer[GraduationRecord]):
    result = serializers.SerializerMethodField()

    class Meta:
        model = GraduationRecord
        fields = ["id", "household", "triggered_by", "graduated_at", "result", "updated_at"]

    def get_result(self, record: GraduationRecord) -> dict[str, Any]:
        """The evaluation snapshot taken at graduation (ADR 0012)."""
        result: dict[str, Any] = record.result
        return result
