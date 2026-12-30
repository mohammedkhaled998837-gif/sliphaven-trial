"""Berth-days the marina could not sell, and why.

Two things take a berth off the market: a closure, where the dock closes it for
work or weather, and a suspension, where a contract keeps the berth but is not
billed for the days the boat is away. Both are days the marina could not let to
anyone else, so they are counted together against the days it could have sold.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.periods import DateRange
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.closures import ClosureRepository


@dataclass(frozen=True, slots=True)
class LostDays:
    """Days a berth could not be sold, by cause."""

    closed: int
    suspended: int

    @property
    def total(self) -> int:
        return self.closed + self.suspended


@dataclass(frozen=True, slots=True)
class LostReport:
    period: DateRange
    capacity_days: int
    lost: LostDays

    @property
    def share(self) -> Decimal:
        if self.capacity_days == 0:
            return Decimal(0)
        return (Decimal(self.lost.total) / Decimal(self.capacity_days)).quantize(Decimal("0.0001"))

    @property
    def sellable_days(self) -> int:
        return max(0, self.capacity_days - self.lost.total)


def build_lost_report(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> LostReport:
    """Days lost to closures and suspensions against the days that could be sold."""
    berths = BerthRepository(connection, clock).list_all()
    berths_on_dock: dict[str, int] = {}
    for berth in berths:
        berths_on_dock[berth.dock_id] = berths_on_dock.get(berth.dock_id, 0) + 1
    capacity = sum(period.days for berth in berths if berth.is_bookable)
    closed = 0
    for closure in ClosureRepository(connection, clock).list_all():
        overlap = closure.period.intersection(period)
        if overlap is None or overlap.days < 1:
            continue
        if closure.berth_id is not None:
            closed += overlap.days
        elif closure.dock_id is not None:
            closed += overlap.days * berths_on_dock.get(closure.dock_id, 0)
    suspended = 0
    rows = connection.execute(
        "SELECT start_date, end_date FROM contract_suspensions "
        "WHERE end_date > ? AND start_date < ?",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    for row in rows:
        window = DateRange(
            date.fromisoformat(str(row["start_date"])), date.fromisoformat(str(row["end_date"]))
        )
        overlap = window.intersection(period)
        if overlap is not None:
            suspended += overlap.days
    return LostReport(
        period=period, capacity_days=capacity, lost=LostDays(closed=closed, suspended=suspended)
    )
