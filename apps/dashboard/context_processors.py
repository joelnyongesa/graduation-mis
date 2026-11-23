"""Template context shared by every page: theme choice and demo-mode login buttons."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

THEME_COOKIE = "theme"
THEMES = ("auto", "light", "dark")


def ui(request: HttpRequest) -> dict[str, Any]:
    theme = request.COOKIES.get(THEME_COOKIE, "auto")
    return {
        "theme": theme if theme in THEMES else "auto",
        "demo_mode": bool(settings.DEMO_MODE and settings.DEMO_USER_PASSWORD),
    }
