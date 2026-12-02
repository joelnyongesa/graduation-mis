"""Django admin for cohorts, households and participants.

Households and participants are created only through the services (codes, scoring, consent),
so the admin cannot add them. ParticipantIdentity is not registered: masking and audited
"reveal" arrive in Phase 3 (SPEC.md Â§7). Search covers codes only, because the admin puts
the search text in the URL and names must not appear there (SPEC.md Â§8.4).
"""

from typing import Any, cast

from django import forms
from django.contrib import admin, messages
from django.contrib.admin import helpers
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from django.template.response import TemplateResponse
from django.utils.translation import gettext_lazy as _

from apps.core.models import User

from .models import Cohort, ConsentRecord, ExitReason, Household, Participant
from .services import anonymise_participant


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
    actions = ("anonymise_selected",)

    @admin.action(description=_("Exit and anonymise selected participants (cannot be undone)"))
    def anonymise_selected(
        self, request: HttpRequest, queryset: QuerySet[Participant]
    ) -> TemplateResponse | None:
        """Ask for a reason and a confirmation, then call anonymise_participant for each one.

        Runs as the signed-in user, so they need a membership that may enrol in each
        participant's programme; participants they may not exit are refused and listed.
        """
        form = AnonymiseForm(request.POST if request.POST.get("post") == "yes" else None)
        if not form.is_valid():
            context = {
                **self.admin_site.each_context(request),
                "title": _("Exit and anonymise participants"),
                "opts": self.model._meta,
                "participants": queryset.order_by("code"),
                "form": form,
                "action": "anonymise_selected",
                "action_checkbox_name": helpers.ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(
                request, "admin/participants/participant/anonymise_confirmation.html", context
            )
        user = cast(User, request.user)  # the admin only serves signed-in staff
        done: list[str] = []
        refused: list[str] = []
        for participant in queryset.select_related("household__programme").order_by("code"):
            try:
                anonymise_participant(participant, form.cleaned_data["reason"], by=user)
                done.append(participant.code)
            except (PermissionDenied, ValidationError):
                refused.append(participant.code)
        if done:
            self.message_user(request, _("Anonymised: %s") % ", ".join(done), messages.SUCCESS)
        if refused:
            self.message_user(
                request,
                _("Not changed (already anonymised, or not allowed for your role): %s")
                % ", ".join(refused),
                messages.WARNING,
            )
        return None


class AnonymiseForm(forms.Form):
    reason = forms.ChoiceField(label=_("Exit reason"), choices=ExitReason.choices)
    confirm = forms.BooleanField(
        label=_("I understand names and identity data will be removed permanently."),
        required=True,
    )
