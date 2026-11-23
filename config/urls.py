"""Root URL configuration."""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path

from apps.core.views import healthz
from apps.dashboard.views import LoginView

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    # URLPathVersioning reads <version>; only "v1" is allowed (settings ALLOWED_VERSIONS).
    re_path(r"^api/(?P<version>v1)/", include("apps.api.urls")),
    path("admin/", admin.site.urls),
    path("accounts/login/", LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("apps.dashboard.urls")),
]
