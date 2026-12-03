"""Production settings (Cloud Run or a single on-premise VM behind TLS).

Required environment variables: DJANGO_SECRET_KEY, DJANGO_ALLOWED_HOSTS, DATABASE_URL.
Startup fails loudly if any is missing.
"""

from .base import *

DEBUG = env.bool("DJANGO_DEBUG", default=False)

SECRET_KEY = env("DJANGO_SECRET_KEY")

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")

DATABASES = {"default": database_config(env("DATABASE_URL"))}

# --- HTTPS. Cloud Run terminates TLS and forwards the original scheme in this header.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
# Platform health probes call the container over plain HTTP; do not redirect them.
SECURE_REDIRECT_EXEMPT = [r"^healthz$", r"^health$"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Start HSTS at 30 days without subdomains or preload; raise it once HTTPS is proven.
SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

# --- Static files: hashed, compressed, served by whitenoise.
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Logs: one JSON object per line on stdout (read by Cloud Logging or `docker logs`).
LOGGING["handlers"]["console"]["formatter"] = "json"

# --- API docs: the OpenAPI schema and Swagger UI are for authenticated clients only (§9).
SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"] = ["apps.api.access.IsApiClient"]
