"""How full the yard is already booked to be, month by month, ahead of the season.

Occupancy reports look back. The bookings the marina already holds look forward, and the number that
matters in a sales meeting is the one nobody can change: how much of next month is already sold and
what the rest of it is worth if it sells at the tariff.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.occupancy import occupancy_series
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds


@dataclass(frozen=True, slots=True)
class MonthForecast:
    """One month ahead: what is booked, what is free, and what the free days are worth."""

    month: str
    booked_days: int
    capacity_days: int
    daily_rate: Money

    @property
    def free_days(self) -> int:
        return max(0, self.capacity_days - self.booked_days)

    @property
    def worth(self) -> Money:
        """What the free berth-days would earn if they sold at the rate the report was priced at."""
        return Money(self.daily_rate.cents * self.free_days)


@dataclass(frozen=True, slots=True)
class Forecast:
    months: tuple[MonthForecast, ...]

    @property
    def booked_days(self) -> int:
        return sum(row.booked_days for row in self.months)

    @property
    def free_days(self) -> int:
        return sum(row.free_days for row in self.months)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.months)

    @property
    def fullest(self) -> MonthForecast | None:
        if not self.months:
            return None
        return max(
            self.months,
            key=lambda row: (row.booked_days / row.capacity_days) if row.capacity_days else 0,
        )


def build_forecast(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    starting: date,
    months: int,
    daily_rate: Money,
) -> Forecast:
    """Occupancy for the months ahead, from the agreements already on the books."""
    last = starting
    for _ in range(max(0, months - 1)):
        year, month = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
        last = date(year, month, 1)
    series = occupancy_series(
        connection, clock, months=months, ending=month_bounds(last.year, last.month)
    )
    return Forecast(
        months=tuple(
            MonthForecast(
                month=row.month,
                booked_days=row.occupied_days,
                capacity_days=row.capacity_days,
                daily_rate=daily_rate,
            )
            for row in series
        )
    )


def forecast_window(starting: date, months: int) -> DateRange:
    """The whole span the forecast covers, for a caller that wants one period."""
    last = starting
    for _ in range(max(0, months - 1)):
        year, month = (last.year + 1, 1) if last.month == 12 else (last.year, last.month + 1)
        last = date(year, month, 1)
    end = date(last.year + 1, 1, 1) if last.month == 12 else date(last.year, last.month + 1, 1)
    return DateRange(starting, end)
