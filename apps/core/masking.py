"""Masking of sensitive identity values for display (SPEC.md §7).

National IDs and phone numbers are never shown in full by default. The masked form keeps only the
last three characters, which is enough for a user to confirm "is this the right person?" without
exposing the whole value. Revealing the full value is a separate, audit-logged action.
"""

MASK = "•••••"
_SHORT_MASK = "•••"
_VISIBLE_CHARS = 3


def mask_value(value: str) -> str:
    """Return `value` masked for display, showing only its last three characters.

    An empty string stays empty. A value of three characters or fewer is fully hidden, so a short
    value is never revealed in its entirety. Slicing works on Unicode code points, not bytes.
    """
    if not value:
        return ""
    if len(value) <= _VISIBLE_CHARS:
        return _SHORT_MASK
    return MASK + value[-_VISIBLE_CHARS:]
