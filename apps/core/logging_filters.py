"""Logging filter that redacts personal data before a record is written (SPEC.md §8.3).

Services log codes and UUIDs only. This filter is the safety net for mistakes: it redacts the values
of known personal-data keys wherever they show up in a record:

- in a dict passed as a log argument (`logger.info("saved %s", {"first_name": ...})`),
- in `extra=` attributes (`logger.info("saved", extra={"phone_number": ...})`),
- in `key=value` or `"key": "value"` text inside the formatted message.

It matches keys, not values: a name typed into a free-text message without its key is not caught.
Exception tracebacks are not rewritten.
"""

import logging
import re
from collections.abc import Mapping
from typing import Any

REDACTED = "[redacted]"

PII_KEYS = frozenset(
    {
        "first_name",
        "last_name",
        "full_name",
        "national_id",
        "phone_number",
        "email",
        "notes",
    }
)

# key, then optional closing quote, then ":" or "=", then a quoted value or a bare token.
_PATTERN = re.compile(
    r"\b(?P<key>"
    + "|".join(sorted(PII_KEYS))
    + r""")\b(?P<sep>["']?\s*[:=]\s*)(?P<value>"[^"]*"|'[^']*'|[^\s,;})\]]+)"""
)


def _replace(match: re.Match[str]) -> str:
    value = match.group("value")
    quote = value[0] if value[:1] in {'"', "'"} else ""
    return f"{match.group('key')}{match.group('sep')}{quote}{REDACTED}{quote}"


def redact_text(text: str) -> str:
    """`text` with the values of `key=value` / `"key": "value"` pairs for PII keys redacted."""
    return _PATTERN.sub(_replace, text)


def redact_value(value: Any) -> Any:
    """A copy of `value` with PII keys redacted in dicts at any depth; other values unchanged."""
    if isinstance(value, Mapping):
        return {
            key: REDACTED if key in PII_KEYS else redact_value(item) for key, item in value.items()
        }
    if isinstance(value, list | tuple):
        return type(value)(redact_value(item) for item in value)
    return value


class PiiRedactingFilter(logging.Filter):
    """Redact personal data in a log record. Never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        for key in PII_KEYS & record.__dict__.keys():
            setattr(record, key, REDACTED)
        if record.args:
            record.args = redact_value(record.args)
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - a bad format string is logging's problem, not ours
            return True
        record.msg = redact_text(message)
        record.args = None
        return True
