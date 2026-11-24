"""Sign-in, password reset, programme switcher and theme (wireframes 01, 02, M01, M02, M04)."""

from __future__ import annotations

from typing import Any, cast

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from apps.core.demo import DEMO_USERS
from apps.core.models import ProgrammeMembership, Role, User
from apps.core.permissions import AREA_SCOPED_ROLES, Capability, capabilities_of

from ..access import short_name
from ..context_processors import THEME_COOKIE, THEMES

# Short labels for the demo buttons, as on the phone sign-in board (M01).
DEMO_LABELS = {
    Role.PROGRAMME_ADMIN: "Programme Admin",
    Role.ME_OFFICER: "M&E Officer",
    Role.FIELD_MENTOR: "Field Mentor",
    Role.GOVERNMENT_VIEWER: "Gov. Viewer",
}


class LoginView(auth_views.LoginView):
    """Django's login view, plus one-tap demo buttons when DEMO_MODE is on (ADR 0007)."""

    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        if settings.DEMO_MODE and settings.DEMO_USER_PASSWORD:
            context["demo_accounts"] = [
                (email, DEMO_LABELS[Role(role)]) for email, role in DEMO_USERS.items()
            ]
            context["demo_password"] = settings.DEMO_USER_PASSWORD
        return context


class PasswordResetView(auth_views.PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    success_url = reverse_lazy("password_reset_done")


class PasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")


class PasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


def _landing(membership: ProgrammeMembership) -> str:
    """Where a role starts: Field Mentors on their home page, everyone else on the overview."""
    code = membership.programme.code
    if Role(membership.role) in AREA_SCOPED_ROLES:
        return str(reverse_lazy("dashboard:mentor-home", args=[code]))
    return str(reverse_lazy("dashboard:overview", args=[code]))


@login_required
@require_GET
def home(request: HttpRequest) -> HttpResponse:
    """Programme switcher (board 02); goes straight on when there is only one programme."""
    user = cast(User, request.user)  # login_required guarantees a real user
    memberships = [
        m
        for m in ProgrammeMembership.objects.filter(user=user, programme__is_active=True)
        .select_related("programme")
        .annotate(households=Count("programme__households", distinct=True))
        .order_by("programme__name")
        if Capability.VIEW_DASHBOARD in capabilities_of(m)
    ]
    if len(memberships) == 1:
        return redirect(_landing(memberships[0]))
    cards = [
        {
            "membership": m,
            "programme": m.programme,
            "role_label": Role(m.role).label,
            "url": _landing(m),
            "households": getattr(m, "households", 0),  # annotated above
        }
        for m in memberships
    ]
    return render(
        request,
        "dashboard/switcher.html",
        {
            "cards": cards,
            "user_short": short_name(user.full_name, user.email),
            "first_name": user.full_name.split(" ")[0],
        },
    )


@require_POST
def set_theme(request: HttpRequest) -> HttpResponse:
    """Remember system, light or dark in a cookie, so the server renders it on first paint."""
    theme = request.POST.get("theme", "system")
    target = request.POST.get("next", "/")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        target = "/"
    response = redirect(target)
    if theme in THEMES:
        response.set_cookie(
            THEME_COOKIE,
            theme,
            max_age=60 * 60 * 24 * 365,
            samesite="Lax",
            secure=request.is_secure(),
        )
    return response
