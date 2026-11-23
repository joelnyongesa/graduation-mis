"""Root URL configuration."""

from django.contrib import admin
from django.urls import include, path, re_path

from apps.core.views import healthz

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    # URLPathVersioning reads <version>; only "v1" is allowed (settings ALLOWED_VERSIONS).
    re_path(r"^api/(?P<version>v1)/", include("apps.api.urls")),
    path("admin/", admin.site.urls),
]
