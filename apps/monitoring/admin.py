"""Django admin for outcome surveys, graduation criteria and mentor visits.

Surveys are created only by `services.record_outcome_survey` (and later Kobo ingestion), so
the admin shows them read-only. Graduation criteria are programme configuration, edited here
like Programme; the model's clean() validates every save (ModelAdmin runs full_clean).
"""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import GraduationCriterion, GraduationRecord, MentorVisit, OutcomeSurvey


@admin.register(OutcomeSurvey)
class OutcomeSurveyAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("household", "round", "conducted_on", "food_secure", "children_in_school")
    list_filter = ("round", "household__programme")
    list_select_related = ("household",)
    # Household codes only: the admin puts the search text in the URL (SPEC.md §8.4).
    search_fields = ("household__code",)
    date_hierarchy = "conducted_on"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(GraduationCriterion)
class GraduationCriterionAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    list_display = ("programme", "metric", "operator", "value", "is_active")
    list_filter = ("programme", "is_active")
    list_select_related = ("programme",)
    fields = ("programme", "metric", "operator", "value", "is_active", "created_at", "updated_at")
    readonly_fields = ("created_at", "updated_at")

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        # Untick "active" instead, so the criteria history stays in the database and audit log.
        return False


@admin.register(MentorVisit)
class MentorVisitAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Read-only: visits are recorded by field mentors through `services.record_mentor_visit`."""

    list_display = ("business", "visited_on", "mentor")
    list_filter = ("business__programme",)
    list_select_related = ("business", "mentor")
    search_fields = ("business__code",)
    date_hierarchy = "visited_on"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(GraduationRecord)
class GraduationRecordAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Read-only: graduations are made by `graduation.graduate_household`."""

    list_display = ("household", "graduated_at", "triggered_by")
    list_filter = ("household__programme",)
    list_select_related = ("household", "triggered_by")
    search_fields = ("household__code",)

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False
