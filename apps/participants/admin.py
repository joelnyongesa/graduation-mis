"""Django admin for cohorts, households and participants.

Households and participants are created only through the services (codes, scoring, consent),
so the admin cannot add them. ParticipantIdentity is not registered: masking and audited
"reveal" arrive in Phase 3 (SPEC.md §7). Search covers codes only, because the admin puts
the search text in the URL and names must not appear there (SPEC.md §8.4).
"""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import Cohort, ConsentRecord, Household, Participant


@admin.register(Cohort)
class CohortAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("name", "programme", "start_date", "end_date")
    list_filter = ("programme",)
    list_select_related = ("programme",)
    search_fields = ("name",)
    readonly_fields = ("created_at", "updated_at")


class CreatedByServiceOnlyAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """No add or delete in the admin: records come from services and are never deleted
    (participants leave through the exit-and-anonymise flow instead)."""

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Household)
class HouseholdAdmin(CreatedByServiceOnlyAdmin):
    list_display = ("code", "programme", "area", "size", "eligibility_score")
    list_filter = ("programme",)
    list_select_related = ("programme", "area__programme")
    search_fields = ("code",)
    # Answers and score stay together: changing answers without rescoring would make them disagree.
    readonly_fields = (
        "code",
        "programme",
        "area",
        "eligibility_answers",
        "eligibility_score",
        "created_at",
        "updated_at",
    )
    fields = ("code", "programme", "area", "size", "eligibility_answers", "eligibility_score")


class ConsentRecordInline(admin.TabularInline):  # type: ignore[type-arg]
    model = ConsentRecord
    extra = 0
    can_delete = False
    fields = ("consent_version", "obtained_at", "obtained_by", "method", "withdrawn_at")
    readonly_fields = fields

    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Participant)
class ParticipantAdmin(CreatedByServiceOnlyAdmin):
    list_display = ("code", "household", "cohort", "sex", "year_of_birth", "status")
    list_filter = ("status", "sex", "cohort__programme")
    list_select_related = ("household", "cohort__programme")
    search_fields = ("code", "household__code")
    # Status changes go through services (graduation, exit and anonymisation in later phases).
    readonly_fields = (
        "code",
        "household",
        "cohort",
        "status",
        "exit_reason",
        "anonymised_at",
        "created_at",
        "updated_at",
    )
    fields = (
        "code",
        "household",
        "cohort",
        "first_name",
        "last_name",
        "sex",
        "year_of_birth",
        "status",
        "exit_reason",
        "anonymised_at",
    )
    inlines = (ConsentRecordInline,)
