"""Occupancy over a period, per berth and per dock.

Occupied days are the union of the blocking windows, not their sum: a stay that
runs inside a contract's window is one occupied berth, not two.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.domain.reports.ratios import utilisation
from sliphaven.domain.reports.series import labelled_months
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth
from sliphaven.store.repositories.occupancy import OccupancyWindow


@dataclass(frozen=True, slots=True)
class BerthOccupancy:
    berth: Berth
    occupied_days: int
    capacity_days: int
    #: Occupied days on which the berth was only closed, with nobody on it or holding it.
    closed_days: int = 0

    @property
    def utilisation(self) -> Decimal:
        return utilisation(self.occupied_days, self.capacity_days)


@dataclass(frozen=True, slots=True)
class OccupancyReport:
    period: DateRange
    rows: tuple[BerthOccupancy, ...]

    @property
    def occupied_days(self) -> int:
        return sum(row.occupied_days for row in self.rows)

    @property
    def closed_days(self) -> int:
        return sum(row.closed_days for row in self.rows)

    @property
    def capacity_days(self) -> int:
        return sum(row.capacity_days for row in self.rows)

    @property
    def utilisation(self) -> Decimal:
        return utilisation(self.occupied_days, self.capacity_days)

    def by_dock(self) -> dict[str, tuple[int, int]]:
        grouped: dict[str, tuple[int, int]] = {}
        for row in self.rows:
            occupied, capacity = grouped.get(row.berth.dock_id, (0, 0))
            grouped[row.berth.dock_id] = (
                occupied + row.occupied_days,
                capacity + row.capacity_days,
            )
        return grouped


def occupied_days(windows: Iterable[OccupancyWindow], period: DateRange) -> int:
    """Days covered by at least one blocking window inside ``period``."""
    spans: list[tuple[date, date]] = []
    for window in windows:
        if not window.is_blocking:
            continue
        overlap = window.period.intersection(period)
        if overlap is not None and overlap.days > 0:
            spans.append((overlap.start, overlap.end))
    if not spans:
        return 0
    spans.sort()
    total = 0
    current_start, current_end = spans[0]
    for start, end in spans[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += (current_end - current_start).days
            current_start, current_end = start, end
    total += (current_end - current_start).days
    return total


def build_occupancy(
    berths: Sequence[Berth], windows: Sequence[OccupancyWindow], period: DateRange
) -> OccupancyReport:
    rows = []
    for berth in berths:
        mine = [
            window
            for window in windows
            if window.berth_id == berth.id
            or (window.berth_id is None and window.dock_id == berth.dock_id)
        ]
        taken = occupied_days(mine, period)
        rows.append(
            BerthOccupancy(
                berth=berth,
                occupied_days=taken,
                capacity_days=period.days if berth.is_bookable else 0,
                closed_days=taken - occupied_days((w for w in mine if w.kind != "closure"), period),
            )
        )
    return OccupancyReport(period=period, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class OccupancyMonth:
    """One month of the yard: berth-days sold against berth-days the marina had."""

    month: str
    occupied_days: int
    capacity_days: int

    @property
    def utilisation(self) -> Decimal:
        return utilisation(self.occupied_days, self.capacity_days)


def occupancy_series(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    months: int,
    ending: DateRange,
) -> list[OccupancyMonth]:
    """Occupancy month by month, oldest first.

    A single window answers how full the yard was. The series answers whether the season filled
    late, which is the difference between a dock that needs a price rise and one that needs a
    waiting list.
    """
    from sliphaven.store.repositories.berths import BerthRepository
    from sliphaven.store.repositories.occupancy import OccupancyRepository

    berths = BerthRepository(connection, clock).list_all()
    found: list[OccupancyMonth] = []
    for label, window in labelled_months(months, ending=ending):
        windows = OccupancyRepository(connection, clock).windows(window)
        report = build_occupancy(berths, windows, window)
        found.append(
            OccupancyMonth(
                month=label,
                occupied_days=report.occupied_days,
                capacity_days=report.capacity_days,
            )
        )
    return found
