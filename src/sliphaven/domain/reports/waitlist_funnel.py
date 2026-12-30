"""What happened to the boats that joined the waiting list.

A waiting list that fills and never empties is a list of people the marina disappointed quietly.
This reads the audit trail the waiting list writes and counts what became of each entry: offered,
placed, withdrawn or left waiting, so the office sees whether the list converts or only grows.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.periods import DateRange
from sliphaven.spec.enums import WaitlistStatus
from sliphaven.store.repositories.audit import AuditRepository
from sliphaven.store.repositories.waitlist import WaitlistRepository


@dataclass(frozen=True, slots=True)
class Funnel:
    """The waiting list counted by what became of it."""

    joined: int
    placed: int
    withdrawn: int
    waiting: int

    @property
    def settled(self) -> int:
        return self.placed + self.withdrawn

    @property
    def conversion(self) -> Decimal:
        """The share of the entries that became a berth, over the ones that were settled."""
        if self.settled == 0:
            return Decimal(0)
        return (Decimal(self.placed) / Decimal(self.settled)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class FunnelReport:
    period: DateRange
    funnel: Funnel
    offered_in_period: int
    placed_in_period: int
    withdrawn_in_period: int
    by_class: tuple[tuple[str, int], ...]


def build_funnel_report(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> FunnelReport:
    """What the waiting list did in a window, and what it looks like now."""
    events = AuditRepository(connection, clock).between(
        f"{period.start.isoformat()}T00:00:00", f"{period.end.isoformat()}T00:00:00"
    )
    offered = placed = withdrawn = joined = 0
    for event in events:
        if event.action == "waitlist.add":
            joined += 1
        elif event.action == "waitlist.status":
            detail = json.loads(event.detail or "{}")
            to = str(detail.get("to", ""))
            if to == WaitlistStatus.OFFERED.value:
                offered += 1
            elif to == WaitlistStatus.PLACED.value:
                placed += 1
            elif to == WaitlistStatus.WITHDRAWN.value:
                withdrawn += 1
    waiting = WaitlistRepository(connection, clock).list_waiting()
    by_class: dict[str, int] = {}
    for entry in waiting:
        by_class[entry.berth_class.value] = by_class.get(entry.berth_class.value, 0) + 1
    return FunnelReport(
        period=period,
        funnel=Funnel(
            joined=len(waiting),
            placed=placed,
            withdrawn=withdrawn,
            waiting=len(waiting),
        ),
        offered_in_period=offered,
        placed_in_period=placed,
        withdrawn_in_period=withdrawn,
        by_class=tuple(sorted(by_class.items())),
    )
