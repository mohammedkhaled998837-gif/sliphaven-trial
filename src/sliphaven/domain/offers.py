"""Offers that lapse.

A berth offered to a waiting candidate is held for a few days. When nobody
answers, the offer lapses and the entry goes back to waiting, so the next
candidate can be offered the berth instead of it sitting behind a silent offer.
The deadline is the marina's: seven days unless it says otherwise.
"""

from __future__ import annotations

import sqlite3

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.spec.entities import WaitlistEntry
from sliphaven.spec.enums import WaitlistStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.waitlist import WaitlistRepository

DEFAULT_OFFER_DAYS = 7


def expire_offers(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    days: int = DEFAULT_OFFER_DAYS,
    actor: str,
) -> tuple[WaitlistEntry, ...]:
    """Return every offer older than ``days`` to the waiting list."""
    if days < 1:
        raise ValidationError("an offer must stand for at least one day", given=days)
    with transaction(connection):
        repository = WaitlistRepository(connection, clock)
        lapsed = repository.lapsed_offers(clock.today(), days=days)
        return tuple(
            repository.set_status(entry.id, WaitlistStatus.WAITING, actor=actor) for entry in lapsed
        )
