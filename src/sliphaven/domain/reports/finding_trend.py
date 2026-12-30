"""What the dock walks find month by month, and whether the yard is keeping up.

One walk tells the office what is wrong today. The months together tell it whether the yard is
winning: findings raised against findings closed, and how long the ones that closed took. A yard
that raises nine a month and closes eight has a growing list and a season coming.

A month with nothing raised is not a good month if nothing was closed either: it is a month nobody
walked the dock, and the report says so by leaving both figures at zero.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.store.repositories.inspections import FindingRepository


@dataclass(frozen=True, slots=True)
class TrendMonth:
    """One month of findings: what came in, what went out, and what was left standing."""

    month: str
    raised: int
    closed: int
    urgent: int
    average_days: float

    @property
    def net(self) -> int:
        """The change in the standing list: positive means the yard is falling behind."""
        return self.raised - self.closed


@dataclass(frozen=True, slots=True)
class FindingTrend:
    """Findings month by month over a window, oldest first."""

    months: tuple[TrendMonth, ...]

    @property
    def raised(self) -> int:
        return sum(month.raised for month in self.months)

    @property
    def closed(self) -> int:
        return sum(month.closed for month in self.months)

    @property
    def behind(self) -> bool:
        """True when the window closed fewer findings than it raised."""
        return self.closed < self.raised

    @property
    def worst(self) -> TrendMonth | None:
        """The month that left the most standing, which is the one to explain."""
        return max(self.months, key=lambda month: month.net, default=None)


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _month_starts(end: date, months: int) -> list[date]:
    """The first day of each of the last ``months`` months, oldest first."""
    starts: list[date] = []
    year, month = end.year, end.month
    for _ in range(months):
        starts.append(date(year, month, 1))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(starts))


def build_finding_trend(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    months: int = 6,
) -> FindingTrend:
    """Findings raised and closed month by month, oldest first."""
    if months < 1:
        raise ValueError("a trend needs at least one month")
    starts = _month_starts(clock.today(), months)
    window_start = starts[0]
    horizon = date.fromordinal(clock.today().toordinal() + 1)
    findings = FindingRepository(connection, clock).between(window_start, horizon)
    buckets: dict[str, list[list[int]]] = {}
    for start in starts:
        buckets[_month_key(start)] = [[0, 0, 0, 0]]
    for finding in findings:
        key = _month_key(finding.raised_on)
        bucket = buckets.get(key)
        if bucket is None:
            continue
        bucket[0][0] += 1
        if finding.severity == "urgent":
            bucket[0][2] += 1
        if finding.closed_on is not None and _month_key(finding.closed_on) == key:
            bucket[0][1] += 1
            bucket[0][3] += (finding.closed_on - finding.raised_on).days
    rows = []
    for key, (raised, closed, urgent, days) in ((k, v[0]) for k, v in buckets.items()):
        rows.append(
            TrendMonth(
                month=key,
                raised=raised,
                closed=closed,
                urgent=urgent,
                average_days=round(days / closed, 1) if closed else 0.0,
            )
        )
    return FindingTrend(months=tuple(rows))
