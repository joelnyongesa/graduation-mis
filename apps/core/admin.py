"""Django admin for users and programme configuration."""

from typing import ClassVar

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.forms import AdminUserCreationForm, UserChangeForm
from django.utils.translation import gettext_lazy as _

from .models import AdminArea, Programme, User


# Django's admin classes are generic only in the type stubs, not at runtime, so they cannot
# be subscripted here without the django-stubs-ext runtime patch (an extra dependency).
class UserCreationAdminForm(AdminUserCreationForm):  # type: ignore[type-arg]
    class Meta:
        model = User
        fields = ("email", "full_name")


class UserChangeAdminForm(UserChangeForm):  # type: ignore[type-arg]
    class Meta:
        model = User
        fields = (
            "email",
            "password",
            "full_name",
            "is_active",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )
        field_classes: ClassVar[dict[str, type]] = {}


@admin.register(User)
class UserAdmin(DjangoUserAdmin):  # type: ignore[type-arg]
    form = UserChangeAdminForm
    add_form = UserCreationAdminForm

    list_display = ("email", "full_name", "is_active", "is_staff", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email", "full_name")
    ordering = ("email",)
    readonly_fields = ("last_login", "created_at", "updated_at")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Profile"), {"fields": ("full_name",)}),
        (
            _("Permissions"),
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        (_("Dates"), {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "usable_password", "password1", "password2"),
            },
        ),
    )


@admin.register(Programme)
class ProgrammeAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Programme configuration (ADR 0003). The model's clean() validates every save."""

    list_display = ("code", "name", "country_code", "currency", "timezone", "is_active")
    list_filter = ("is_active", "country_code")
    search_fields = ("code", "name")
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("name", "code", "code_prefix", "is_active")}),
        (_("Locale"), {"fields": ("country_code", "currency", "timezone")}),
        (_("Configuration"), {"fields": ("admin_level_names", "eligibility_questions")}),
        (_("Dates"), {"fields": ("created_at", "updated_at")}),
    )


@admin.register(AdminArea)
class AdminAreaAdmin(admin.ModelAdmin):  # type: ignore[type-arg]
    """Geography tree. clean() checks the level against the parent and the programme."""

    list_display = ("code", "name", "level_name", "parent", "programme")
    list_filter = ("programme", "level")
    list_select_related = ("programme", "parent__programme")
    search_fields = ("code", "name")
    autocomplete_fields = ("parent",)
    readonly_fields = ("created_at", "updated_at")

    @admin.display(description=_("level"))
    def level_name(self, obj: AdminArea) -> str:
        return obj.level_name
