"""Helpers for django-auditlog."""

REDACTED = "[redacted]"


def redact(value: str) -> str:
    """Mask callable for personal fields: the log shows that a field changed, never its value.

    auditlog's default mask keeps half of the value visible, which would leave part of a name
    or ID in the log after anonymisation (SPEC.md §8.7).
    """
    return REDACTED
