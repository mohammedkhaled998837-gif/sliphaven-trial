"""Days a berth stood empty inside a window, and what they were worth.

Occupancy says how full the yard was. This says where the holes were: which berth, how many days
between one boat and the next, and what those days would have earned at the class's own monthly
tariff. A berth with a fortnight between every contract is a berth with a pricing or a booking
problem, and the two look identical on a total.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.periods import DateRange, season_bounds
from sliphaven.spec.entities import Berth
from sliphaven.spec.enums import BerthStatus, RateUnit, Season
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository

_DAYS_IN_RATE_MONTH = 30


@dataclass(frozen=True, slots=True)
class BerthGap:
    """One berth's empty days in the window."""

    berth_code: str
    dock_code: str
    gap_days: int
    open_days: int
    gaps: int

    @property
    def closed_share(self) -> Decimal:
        """The share of the open days that had a boat on them, as a fraction of one."""
        if self.open_days <= 0:
            return Decimal(0)
        return (Decimal(self.open_days - self.gap_days) / Decimal(self.open_days)).quantize(
            Decimal("0.001")
        )


@dataclass(frozen=True, slots=True)
class GapReport:
    period: DateRange
    rows: tuple[BerthGap, ...]
    daily_rate: Money

    @property
    def gap_days(self) -> int:
        return sum(row.gap_days for row in self.rows)

    @property
    def lost(self) -> Money:
        """What the empty days would have earned at the tariff the report was priced at."""
        return Money(self.daily_rate.cents * self.gap_days)

    @property
    def worst(self) -> tuple[BerthGap, ...]:
        return tuple(row for row in self.rows if row.gap_days > 0)


def _booked_days(connection: sqlite3.Connection, period: DateRange) -> dict[str, list[date]]:
    """Every day each berth had a boat on it inside the window."""
    rows = connection.execute(
        "SELECT berth_id, start_date AS from_date, end_date AS to_date FROM contracts "
        "WHERE status IN ('active', 'suspended') AND end_date > ? AND start_date < ? "
        "UNION ALL "
        "SELECT berth_id, arrival_date, departure_date FROM stays "
        "WHERE status IN ('planned', 'checked_in', 'checked_out') "
        "  AND departure_date > ? AND arrival_date < ?",
        (
            period.start.isoformat(),
            period.end.isoformat(),
            period.start.isoformat(),
            period.end.isoformat(),
        ),
    ).fetchall()
    booked: dict[str, list[date]] = {}
    for row in rows:
        start = max(date.fromisoformat(str(row["from_date"])), period.start)
        end = min(date.fromisoformat(str(row["to_date"])), period.end)
        day = start
        while day < end:
            booked.setdefault(str(row["berth_id"]), []).append(day)
            day += timedelta(days=1)
    return booked


def daily_rate(
    connection: sqlite3.Connection, clock: Clock, period: DateRange
) -> tuple[Money, Berth | None]:
    """The class monthly tariff in force at the window, prorated to a day."""
    season_name, _window = season_bounds(period.start)
    season = Season.parse(season_name)
    plans = RatePlanRepository(connection, clock)
    berths = BerthRepository(connection, clock).list_all()
    for berth in berths:
        plan = plans.resolve(
            berth_class=berth.berth_class, season=season, unit=RateUnit.MONTH, on=period.start
        )
        if plan is not None:
            return Money(plan.amount.cents // _DAYS_IN_RATE_MONTH), berth
    return Money.zero(), None


def build_gap_report(connection: sqlite3.Connection, clock: Clock, period: DateRange) -> GapReport:
    """Empty days per berth in the window, priced at the class tariff in force."""
    booked = _booked_days(connection, period)
    docks = {dock.id: dock.code for dock in DockRepository(connection, clock).list_all()}
    rows: list[BerthGap] = []
    for berth in BerthRepository(connection, clock).list_all():
        if berth.status is not BerthStatus.IN_SERVICE:
            continue
        mine = booked.get(berth.id, [])
        open_days = period.days
        gap_days = max(0, open_days - len(set(mine)))
        gaps = 0
        if mine:
            ordered = sorted(set(mine))
            gaps = sum(1 for earlier, later in pairwise(ordered) if (later - earlier).days > 1)
        rows.append(
            BerthGap(
                berth_code=berth.code,
                dock_code=docks.get(berth.dock_id, "?"),
                gap_days=gap_days,
                open_days=open_days,
                gaps=gaps,
            )
        )
    rows.sort(key=lambda row: (-row.gap_days, row.dock_code, row.berth_code))
    daily, _berth = daily_rate(connection, clock, period)
    return GapReport(period=period, rows=tuple(rows), daily_rate=daily)
