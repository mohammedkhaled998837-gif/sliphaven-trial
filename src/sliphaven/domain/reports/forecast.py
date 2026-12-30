"""How full the marina will be, week by week.

Occupancy answers what happened; a fleet manager asking in June what August
looks like needs the same arithmetic run forward over the bookings already on
the books. Each week is measured against the berths that can be sold, so a week
that is already full reads as full before anyone takes another booking.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.domain.reports.occupancy import build_occupancy
from sliphaven.domain.reports.ratios import utilisation
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository

WEEK = timedelta(days=7)


@dataclass(frozen=True, slots=True)
class ForecastWeek:
    period: DateRange
    occupied_days: int
    capacity_days: int

    @property
    def utilisation(self) -> Decimal:
        return utilisation(self.occupied_days, self.capacity_days)

    @property
    def free_days(self) -> int:
        return self.capacity_days - self.occupied_days


@dataclass(frozen=True, slots=True)
class Forecast:
    period: DateRange
    weeks: tuple[ForecastWeek, ...]
    by_class: dict[BerthClass, tuple[int, int]]

    @property
    def utilisation(self) -> Decimal:
        capacity = sum(week.capacity_days for week in self.weeks)
        if capacity == 0:
            return Decimal(0)
        occupied = sum(week.occupied_days for week in self.weeks)
        return (Decimal(occupied) / Decimal(capacity)).quantize(Decimal("0.0001"))

    @property
    def occupied_days(self) -> int:
        return sum(week.occupied_days for week in self.weeks)

    @property
    def capacity_days(self) -> int:
        return sum(week.capacity_days for week in self.weeks)

    @property
    def busiest(self) -> ForecastWeek | None:
        return max(self.weeks, key=lambda week: week.utilisation, default=None)


def build_forecast(connection: sqlite3.Connection, clock: Clock, period: DateRange) -> Forecast:
    """Booked berth-days against sellable berth-days, week by week."""
    berths = BerthRepository(connection, clock).list_all()
    windows = OccupancyRepository(connection, clock).windows(period)
    weeks: list[ForecastWeek] = []
    cursor = period.start
    while cursor < period.end:
        slice_end = min(cursor + WEEK, period.end)
        slice_ = DateRange(cursor, slice_end)
        report = build_occupancy(berths, windows, slice_)
        weeks.append(
            ForecastWeek(
                period=slice_,
                occupied_days=report.occupied_days,
                capacity_days=report.capacity_days,
            )
        )
        cursor = slice_end
    by_class: dict[BerthClass, tuple[int, int]] = {}
    for row in build_occupancy(berths, windows, period).rows:
        occupied, capacity = by_class.get(row.berth.berth_class, (0, 0))
        by_class[row.berth.berth_class] = (
            occupied + row.occupied_days,
            capacity + row.capacity_days,
        )
    return Forecast(period=period, weeks=tuple(weeks), by_class=by_class)
