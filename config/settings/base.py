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
    "apps.core",
    "apps.participants",
    "apps.livelihoods",
    "apps.monitoring",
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
            ],
        },
    },
]

AUTH_USER_MODEL = "core.User"

# Until the dashboard exists (Phase 7), sign-in happens in the Django admin.
LOGIN_URL = "admin:login"
LOGIN_REDIRECT_URL = "/admin/"

# Demo mode (ADR 0007). When True, `seed_demo` gives the demo accounts DEMO_USER_PASSWORD so
# they can sign in. Never enable on a real deployment.
DEMO_MODE: bool = env.bool("DEMO_MODE", default=False)
DEMO_USER_PASSWORD: str = env("DEMO_USER_PASSWORD", default="")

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
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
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
