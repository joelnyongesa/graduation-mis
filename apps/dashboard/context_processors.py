"""Template context shared by every page: the theme choice and demo mode."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

THEME_COOKIE = "theme"
# "system" follows the device (prefers-color-scheme); light or dark override it (wireframe M04).
THEMES = ("system", "light", "dark")


def ui(request: HttpRequest) -> dict[str, Any]:
    theme = request.COOKIES.get(THEME_COOKIE, "system")
    return {
        "theme": theme if theme in THEMES else "system",
        "demo_mode": bool(settings.DEMO_MODE and settings.DEMO_USER_PASSWORD),
    }
