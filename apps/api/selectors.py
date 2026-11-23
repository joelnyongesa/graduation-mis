"""Programme-wide reads for API v1 (ADR 0013).

API clients (keys, and Programme Admin / M&E Officer users) see the whole programme, so these
selectors filter by programme only. Access is checked before they run (`access.CanReadApi`).
Each one selects the relations its serializer reads, so a page costs a fixed number of queries.
"""

from __future__ import annotations

from django.db.models import QuerySet

from apps.core.models import AdminArea, Programme
from apps.livelihoods.models import Business, Disbursement, SavingsGroup
from apps.monitoring.models import GraduationRecord, MentorVisit, OutcomeSurvey
from apps.participants.models import Cohort, Household, Participant


def areas_for_api(programme: Programme) -> QuerySet[AdminArea]:
    """The programme's geography."""
    return AdminArea.objects.filter(programme=programme).order_by("level", "code")


def cohorts_for_api(programme: Programme) -> QuerySet[Cohort]:
    """The programme's cohorts."""
    return Cohort.objects.filter(programme=programme).order_by("start_date", "name")


def households_for_api(programme: Programme) -> QuerySet[Household]:
    """The programme's households."""
    return Household.objects.filter(programme=programme).order_by("code")


def participants_for_api(programme: Programme) -> QuerySet[Participant]:
    """The programme's participants. Serializers must never add names or identity fields."""
    return Participant.objects.filter(household__programme=programme).order_by("code")


def businesses_for_api(programme: Programme) -> QuerySet[Business]:
    """The programme's businesses, with owner ids prefetched."""
    return Business.objects.filter(programme=programme).prefetch_related("owners").order_by("code")


def savings_groups_for_api(programme: Programme) -> QuerySet[SavingsGroup]:
    """The programme's Business Savings Groups."""
    return SavingsGroup.objects.filter(programme=programme).order_by("code")


def disbursements_for_api(programme: Programme) -> QuerySet[Disbursement]:
    """Seed-capital tranches of the programme's businesses."""
    return Disbursement.objects.filter(business__programme=programme).order_by(
        "disbursed_on", "business_id", "tranche_number"
    )


def mentor_visits_for_api(programme: Programme) -> QuerySet[MentorVisit]:
    """Mentor visits to the programme's businesses."""
    return MentorVisit.objects.filter(business__programme=programme).order_by(
        "visited_on", "business_id"
    )


def surveys_for_api(programme: Programme) -> QuerySet[OutcomeSurvey]:
    """Outcome surveys of the programme's households."""
    return OutcomeSurvey.objects.filter(household__programme=programme).order_by(
        "conducted_on", "household_id"
    )


def graduation_results_for_api(programme: Programme) -> QuerySet[GraduationRecord]:
    """Graduations recorded in the programme, with the evaluation snapshot."""
    return GraduationRecord.objects.filter(household__programme=programme).order_by("graduated_at")
