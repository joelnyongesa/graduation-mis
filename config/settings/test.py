"""Test settings. Always PostgreSQL, never SQLite (SPEC.md §11).

Does not read `.env`, so test runs do not depend on a developer's local file.
CI sets DATABASE_URL; locally the default matches the Docker Compose database.
"""

from .base import *

DEBUG = False

SECRET_KEY = "test-only-not-a-secret"

ALLOWED_HOSTS = ["testserver", "localhost"]

DATABASES = {
    "default": database_config(
        env(
            "DATABASE_URL",
            default="postgres://graduation_mis:graduation_mis@localhost:5433/graduation_mis",
        )
    )
}

# Fast hashing: tests create many users. Never use outside tests.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

APP_VERSION = "test"

# collectstatic never runs in tests; let whitenoise look files up per request instead of
# scanning STATIC_ROOT at start-up (which would warn that the folder is missing).
WHITENOISE_AUTOREFRESH = True

# Tests never inherit demo mode from the shell; tests that need it use override_settings.
DEMO_MODE = False
DEMO_USER_PASSWORD = ""

# Export tests pass their own folder; the secret is a fixed test value, never used elsewhere.
EXPORT_URI = ""
EXPORT_PSEUDONYM_SECRET = "test-only-pseudonym-secret-0123456789"
