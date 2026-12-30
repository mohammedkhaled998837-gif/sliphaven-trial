"""One month against the same month a year earlier.

A marina's season is a shape, and a month on its own says little: May that billed less than last May
is a different fact from May that billed less than April. This puts the two side by side on the
numbers the office already trusts, and the difference in each.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.collections import build_collections
from sliphaven.domain.reports.occupancy import build_occupancy
from sliphaven.domain.reports.revenue import revenue_for_period
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@dataclass(frozen=True, slots=True)
class Compared:
    """One measure in two months, with what moved between them."""

    name: str
    this_year: Money
    last_year: Money

    @property
    def change(self) -> Money:
        return self.this_year - self.last_year

    @property
    def share(self) -> float:
        """How far it moved, as a share of last year. Zero when last year was zero."""
        if self.last_year.cents == 0:
            return 0.0
        return round(self.change.cents / self.last_year.cents, 3)


@dataclass(frozen=True, slots=True)
class CompareReport:
    this: DateRange
    last: DateRange
    measures: tuple[Compared, ...]
    occupied_days: int
    occupied_days_last: int

    @property
    def moved(self) -> tuple[Compared, ...]:
        return tuple(measure for measure in self.measures if measure.change.cents != 0)


def same_month_last_year(period: DateRange) -> DateRange:
    """The same calendar month a year before the window's start, at the same length."""
    year = period.start.year - 1
    month = period.start.month
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    return DateRange(date(year, month, period.start.day), date(next_year, next_month, 1))


def _occupied(connection: sqlite3.Connection, clock: Clock, period: DateRange) -> int:
    berths = BerthRepository(connection, clock).list_all()
    windows = OccupancyRepository(connection, clock).windows(period)
    return build_occupancy(berths, windows, period).occupied_days


def build_compare_report(
    connection: sqlite3.Connection, clock: Clock, period: DateRange, earlier: DateRange
) -> CompareReport:
    """Billed, collected, revenue and occupancy for a window against the one given beside it."""
    this_collections = build_collections(connection, period)
    last_collections = build_collections(connection, earlier)
    return CompareReport(
        this=period,
        last=earlier,
        measures=(
            Compared("billed", this_collections.billed, last_collections.billed),
            Compared("collected", this_collections.collected, last_collections.collected),
            Compared(
                "revenue",
                revenue_for_period(connection, period).total,
                revenue_for_period(connection, earlier).total,
            ),
        ),
        occupied_days=_occupied(connection, clock, period),
        occupied_days_last=_occupied(connection, clock, earlier),
    )
