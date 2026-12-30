"""Sortable identifiers for records created by the CLI.

Every table keys on a text id. The ids are time-ordered so a plain ``ORDER BY
id`` lists records in creation order, and they are generated from the injected
clock so a test can pin them. Nothing here is security sensitive: the id is an
identifier, never a capability.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32, no I L O U
_TIME_CHARS = 10
_RANDOM_CHARS = 16


def _encode(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_id(prefix: str, *, now: datetime | None = None, randomness: int | None = None) -> str:
    """Return ``<prefix>_<26 characters>`` ordered by creation time.

    ``now`` and ``randomness`` exist so tests can produce a fixed id; the CLI
    always takes the defaults.
    """
    if not prefix or not prefix.replace("_", "").isalnum():
        raise ValueError("an id prefix must be a short alphanumeric label")
    instant = now or datetime.now(tz=timezone.utc)
    if instant.tzinfo is None:
        raise ValueError("id generation needs a timezone-aware instant")
    millis = int(instant.timestamp() * 1000)
    if millis < 0 or millis >= 1 << 50:
        raise ValueError("instant is outside the supported id range")
    tail = secrets.randbits(_RANDOM_CHARS * 5) if randomness is None else randomness
    if tail < 0 or tail >= 1 << (_RANDOM_CHARS * 5):
        raise ValueError("randomness is outside the supported id range")
    return f"{prefix}_{_encode(millis, _TIME_CHARS)}{_encode(tail, _RANDOM_CHARS)}"


def id_prefix(value: str) -> str:
    """The table label encoded in an id, for error messages."""
    head, _, _ = value.partition("_")
    return head
