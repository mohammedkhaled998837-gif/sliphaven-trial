"""Demand for berths: who is waiting, how long, and what is left to sell.

A waiting list only tells the office something when it is read next to supply.
The same number of boats waiting means a different thing when nine berths of
that class are free than when none are, so each class is reported with the
berths of that class that can actually be sold today.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.domain.availability_query import free_berths
from sliphaven.domain.fit import FitPolicy
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class ClassDemand:
    berth_class: BerthClass
    waiting: int
    offered: int
    longest_wait_days: int
    free_berths: int

    @property
    def pressure(self) -> Decimal | None:
        """Boats waiting per free berth; None when there is nothing to sell."""
        if self.free_berths == 0:
            return None
        return (Decimal(self.waiting) / Decimal(self.free_berths)).quantize(Decimal("0.01"))


@dataclass(frozen=True, slots=True)
class WaitlistReport:
    day: date
    by_class: tuple[ClassDemand, ...]

    @property
    def waiting(self) -> int:
        return sum(row.waiting for row in self.by_class)

    @property
    def offered(self) -> int:
        return sum(row.offered for row in self.by_class)

    @property
    def tightest(self) -> ClassDemand | None:
        """The class with the most boats per free berth, or the longest queue."""
        if not self.by_class:
            return None
        return max(
            self.by_class,
            key=lambda row: (row.pressure is None, row.pressure or Decimal(0), row.waiting),
        )


def build_waitlist_report(
    connection: sqlite3.Connection, clock: Clock, day: date, policy: FitPolicy
) -> WaitlistReport:
    """Demand per berth class, next to the berths that class can still sell."""
    rows = connection.execute(
        "SELECT berth_class AS berth_class, status AS status, count(*) AS entries, "
        "min(requested_from) AS oldest FROM waitlist_entries "
        "WHERE status IN (?, ?) GROUP BY berth_class, status",
        (WaitlistStatus.WAITING.value, WaitlistStatus.OFFERED.value),
    ).fetchall()
    tonight = DateRange(day, date.fromordinal(day.toordinal() + 1))
    free_by_class: dict[BerthClass, int] = {}
    for row in free_berths(connection, clock, tonight, policy):
        free_by_class[row.berth.berth_class] = free_by_class.get(row.berth.berth_class, 0) + 1
    waiting: dict[BerthClass, tuple[int, int]] = {}
    offered: dict[BerthClass, int] = {}
    for row in rows:
        berth_class = BerthClass.parse(text(row, "berth_class"))
        count = integer(row, "entries")
        if text(row, "status") == WaitlistStatus.OFFERED.value:
            offered[berth_class] = count
            continue
        oldest = date.fromisoformat(text(row, "oldest"))
        waiting[berth_class] = (count, max(0, (day - oldest).days))
    classes = sorted(
        set(waiting) | set(offered) | set(free_by_class),
        key=lambda member: list(BerthClass).index(member),
    )
    by_class = tuple(
        ClassDemand(
            berth_class=berth_class,
            waiting=waiting.get(berth_class, (0, 0))[0],
            offered=offered.get(berth_class, 0),
            longest_wait_days=waiting.get(berth_class, (0, 0))[1],
            free_berths=free_by_class.get(berth_class, 0),
        )
        for berth_class in classes
    )
    return WaitlistReport(day=day, by_class=by_class)
