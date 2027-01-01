"""Closures that are still ahead, and the bookings they will walk into.

A closure is written down when the job is booked, which is usually weeks before the crane arrives.
By then the berth is sold, sometimes several times over, and the office finds out on the morning the
pontoon shuts that two boats are due on it.

So this reads the closures that start inside a window, says how many days of berth each one takes
off the market, and puts the contracts and stays that overlap it on the same line. The number that
matters is not the days closed but the boats that will have nowhere to be.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.spec.entities import Closure
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@dataclass(frozen=True, slots=True)
class ClosureRow:
    """One closure, what it takes out of service, and who is booked on it."""

    closure: Closure
    where: str
    berths: int
    booked: int

    @property
    def days(self) -> int:
        return self.closure.period.days

    @property
    def starts(self) -> date:
        return self.closure.period.start

    @property
    def berth_days(self) -> int:
        """The days of berth taken off the market: a dock closure takes every berth on it."""
        return self.days * self.berths


@dataclass(frozen=True, slots=True)
class ClosureAhead:
    """The closures starting inside a window, soonest first."""

    start: date
    end: date
    rows: tuple[ClosureRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def days(self) -> int:
        return sum(row.days for row in self.rows)

    @property
    def booked(self) -> int:
        """The bookings that overlap a closure, which is the work the office has to do."""
        return sum(row.booked for row in self.rows)

    @property
    def disturbed(self) -> tuple[ClosureRow, ...]:
        """The closures somebody is already booked into."""
        return tuple(row for row in self.rows if row.booked)


def build_closures_ahead(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> ClosureAhead:
    """Every closure starting in a window, with the bookings it will walk into."""
    berths = BerthRepository(connection, clock)
    docks = DockRepository(connection, clock)
    windows = OccupancyRepository(connection, clock)
    codes = {berth.id: berth.code for berth in berths.list_all()}
    dock_codes = {dock.id: dock.code for dock in docks.list_all()}
    rows: list[ClosureRow] = []
    for closure in ClosureRepository(connection, clock).list_all():
        if not (start <= closure.period.start < end):
            continue
        if closure.dock_id is not None:
            where = f"dock {dock_codes.get(closure.dock_id, '?')}"
            covered = berths.list_all(dock_id=closure.dock_id)
        else:
            where = f"berth {codes.get(closure.berth_id or '', '?')}"
            covered = [berth for berth in berths.list_all() if berth.id == closure.berth_id]
        ids = {berth.id for berth in covered}
        booked = len(
            {
                window.ref_id
                for window in windows.windows(closure.period)
                if window.kind in ("contract", "stay") and window.berth_id in ids
            }
        )
        rows.append(ClosureRow(closure=closure, where=where, berths=len(covered), booked=booked))
    rows.sort(key=lambda row: (row.starts, row.where))
    return ClosureAhead(start=start, end=end, rows=tuple(rows))
