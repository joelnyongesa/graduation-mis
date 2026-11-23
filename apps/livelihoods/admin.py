"""Django admin for businesses, disbursements and savings groups.

Records are created only through the services (codes, owner rules, tranche numbering, membership
dates), so the admin cannot add or delete them. Search covers codes only, because the admin puts
the search text in the URL and names must not appear there (SPEC.md §8.4).
"""

from typing import Any

from django.contrib import admin
from django.http import HttpRequest

from .models import (
    Business,
    BusinessOwner,
    Disbursement,
    SavingsEntry,
    SavingsGroup,
    SavingsGroupMembership,
)


class CreatedByServiceOnlyAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """No add or delete in the admin: records come from services and are never deleted."""

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


class ReadOnlyAdmin(CreatedByServiceOnlyAdmin):
    """View only: every field is read-only."""

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


class BusinessOwnerInline(admin.TabularInline):  # type: ignore[type-arg]
    model = BusinessOwner
    extra = 0
    can_delete = False
    fields = ("participant",)
    readonly_fields = fields

    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(Business)
class BusinessAdmin(CreatedByServiceOnlyAdmin):
    list_display = ("code", "name", "programme", "type", "status", "start_date")
    list_filter = ("programme", "status", "type")
    list_select_related = ("programme",)
    search_fields = ("code",)
    fields = ("code", "programme", "name", "type", "start_date", "status")
    readonly_fields = ("code", "programme", "type", "start_date", "created_at", "updated_at")
    inlines = (BusinessOwnerInline,)


@admin.register(Disbursement)
class DisbursementAdmin(ReadOnlyAdmin):
    list_display = ("business", "tranche_number", "amount", "disbursed_on", "recorded_by")
    list_filter = ("business__programme",)
    list_select_related = ("business", "recorded_by")
    search_fields = ("business__code",)


class SavingsGroupMembershipInline(admin.TabularInline):  # type: ignore[type-arg]
    model = SavingsGroupMembership
    extra = 0
    can_delete = False
    fields = ("participant", "joined_on", "left_on")
    readonly_fields = fields

    def has_add_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(SavingsGroup)
class SavingsGroupAdmin(CreatedByServiceOnlyAdmin):
    list_display = ("code", "name", "programme", "area", "formed_on")
    list_filter = ("programme",)
    list_select_related = ("programme", "area__programme")
    search_fields = ("code",)
    fields = ("code", "programme", "name", "area", "formed_on")
    readonly_fields = ("code", "programme", "area", "formed_on", "created_at", "updated_at")
    inlines = (SavingsGroupMembershipInline,)


@admin.register(SavingsGroupMembership)
class SavingsGroupMembershipAdmin(ReadOnlyAdmin):
    list_display = ("group", "participant", "joined_on", "left_on")
    list_filter = ("group__programme",)
    list_select_related = ("group", "participant")
    search_fields = ("group__code", "participant__code")


@admin.register(SavingsEntry)
class SavingsEntryAdmin(ReadOnlyAdmin):
    list_display = ("group", "member", "entry_type", "amount", "entry_date")
    list_filter = ("entry_type", "group__programme")
    list_select_related = ("group", "member")
    search_fields = ("group__code", "member__code")
