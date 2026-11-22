"""Local development settings. Reads a `.env` file if one exists.

Real environment variables always win over `.env` (Docker Compose relies on this
to point the app at the `db` service).
"""

from pathlib import Path

import environ

# Load .env (if present) before base settings read the environment.
_DOTENV = Path(__file__).resolve().parent.parent.parent / ".env"
if _DOTENV.is_file():
    environ.Env.read_env(_DOTENV)

from .base import *

DEBUG = env.bool("DJANGO_DEBUG", default=True)

SECRET_KEY = env("DJANGO_SECRET_KEY", default="insecure-local-development-key-do-not-use")

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

DATABASES = {
    "default": database_config(
        env(
            "DATABASE_URL",
            default="postgres://graduation_mis:graduation_mis@localhost:5433/graduation_mis",
        )
    )
}
