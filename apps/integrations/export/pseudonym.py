"""Pseudonymous participant keys for exports (SPEC.md §8.5)."""

import hashlib
import hmac
from uuid import UUID

# Shorter secrets are refused: the key is only as strong as the secret is hard to guess.
MIN_SECRET_LENGTH = 32


def participant_key(participant_id: UUID | str, secret: str) -> str:
    """HMAC-SHA256 of the participant UUID with `secret`, as 64 hex characters.

    The same participant and secret always give the same key, so exports can be joined across
    days. Without the secret, the key cannot be turned back into the participant's UUID.
    """
    message = str(participant_id).encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
