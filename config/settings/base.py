"""Settings shared by every environment.

Environment-specific modules (local, test, production) import everything from here
and then set the values that differ: SECRET_KEY, DEBUG, ALLOWED_HOSTS and DATABASES.
See docs/CONFIGURATION.md for every environment variable.
"""

from pathlib import Path
from typing import Any

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()

# Shown by /healthz. Set at image build time (`--build-arg GIT_SHA=...`).
APP_VERSION: str = env("GIT_SHA", default="dev")

# Safe defaults; environment modules override these.
DEBUG = False
ALLOWED_HOSTS: list[str] = []
CSRF_TRUSTED_ORIGINS: list[str] = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # ArrayField form support (Programme.admin_level_names) in the admin.
    "django.contrib.postgres",
    "auditlog",
    "rest_framework",
    # Supplies the API key base model; its own unscoped APIKey is hidden from the admin (ADR 0013).
    "rest_framework_api_key",
    "django_filters",
    "drf_spectacular",
    "django_htmx",
    "apps.core",
    "apps.participants",
    "apps.livelihoods",
    "apps.monitoring",
    "apps.integrations.kobo",
    "apps.integrations.export",
    "apps.api",
    "apps.dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves collected static files; must sit directly after SecurityMiddleware.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Records the signed-in user as the actor on audit log entries.
    "auditlog.middleware.AuditlogMiddleware",
    # Sets request.htmx for views that answer HTMX requests with a partial page.
    "django_htmx.middleware.HtmxMiddleware",
    # Every request starts in UTC; dashboard views switch to the programme's timezone.
    "apps.dashboard.middleware.reset_timezone",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.dashboard.context_processors.ui",
            ],
        },
    },
]

AUTH_USER_MODEL = "core.User"

# Sign-in for the dashboard (Phase 7). The Django admin keeps its own login, for superusers.
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "login"

# Demo mode (ADR 0007). When True, `seed_demo` gives the demo accounts DEMO_USER_PASSWORD so
# they can sign in. Never enable on a real deployment.
DEMO_MODE: bool = env.bool("DEMO_MODE", default=False)
DEMO_USER_PASSWORD: str = env("DEMO_USER_PASSWORD", default="")

# Email, used only for password-reset links. Locally the console backend prints them to the log;
# production sets EMAIL_URL (e.g. smtp+tls://user:password@smtp.example.org:587).
EMAIL_CONFIG = env.email_url("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)
DEFAULT_FROM_EMAIL: str = env("DEFAULT_FROM_EMAIL", default="Graduation MIS <noreply@example.org>")

# Lakehouse export (SPEC.md §10.2, ADR 0017). Empty values make `export_lakehouse` refuse to run.
EXPORT_URI: str = env("EXPORT_URI", default="")
EXPORT_PSEUDONYM_SECRET: str = env("EXPORT_PSEUDONYM_SECRET", default="")

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Store UTC; display in each programme's timezone (SPEC.md §6).
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

# Our own models use UUID primary keys (apps.core.models.BaseModel); this only
# affects third-party models that do not choose a key type.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Reuse database connections for 60 s and check them before use, which also
# copes with serverless Postgres closing idle connections.
DB_CONN_MAX_AGE = 60
DB_CONN_HEALTH_CHECKS = True

LOG_LEVEL: str = env("LOG_LEVEL", default="INFO").upper()

LOGGING: dict[str, Any] = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
        "json": {"()": "apps.core.json_logging.JsonFormatter"},
    },
    # Redacts known personal-data keys in every record before it is written (SPEC.md §8.3).
    "filters": {"pii": {"()": "apps.core.logging_filters.PiiRedactingFilter"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain", "filters": ["pii"]},
    },
    "root": {"handlers": ["console"], "level": LOG_LEVEL},
    "loggers": {
        "django": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}


def database_config(url: str) -> dict[str, Any]:
    """Build the default database settings from a DATABASE_URL."""
    config: dict[str, Any] = environ.Env.db_url_config(url)
    config["CONN_MAX_AGE"] = DB_CONN_MAX_AGE
    config["CONN_HEALTH_CHECKS"] = DB_CONN_HEALTH_CHECKS
    return config


# --- API v1 (SPEC.md §9, ADR 0013). Read-only; every view declares its own permission.
API_THROTTLE_RATE: str = env("API_THROTTLE_RATE", default="120/min")

REST_FRAMEWORK: dict[str, Any] = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # First, so an unauthenticated request gets 401 with "WWW-Authenticate: Api-Key".
        "apps.api.authentication.ApiKeyAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Deny by default: a view that forgets to declare permissions serves nothing.
    "DEFAULT_PERMISSION_CLASSES": ["apps.api.access.DenyAll"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "ALLOWED_VERSIONS": ["v1"],
    "DEFAULT_PAGINATION_CLASS": "apps.api.pagination.StandardPagination",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend"],
    "DEFAULT_THROTTLE_CLASSES": ["apps.api.throttling.ClientRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"client": API_THROTTLE_RATE},
    "EXCEPTION_HANDLER": "apps.api.errors.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS: dict[str, Any] = {
    "TITLE": "Graduation MIS API",
    "DESCRIPTION": "Read-only API v1. Synthetic demo data only. See docs/adr/0013-api-v1.md.",
    "VERSION": "1",
    "SERVE_INCLUDE_SCHEMA": False,
    # Vendored copies under static/vendor/swagger-ui/; no CDN (SPEC.md §4).
    "SWAGGER_UI_DIST": "/" + STATIC_URL + "vendor/swagger-ui",
    "SWAGGER_UI_FAVICON_HREF": "/" + STATIC_URL + "vendor/swagger-ui/favicon-32x32.png",
    "SCHEMA_PATH_PREFIX": r"/api/v1",
}
