"""What a job was quoted at beside what it cost.

A marina quotes a repair before it starts and pays the contractor when it finishes. The difference
is the only measure of how good those quotes are, and a season of jobs running over says the
estimates are guesses rather than prices. The report is the finished jobs of a period, with both
figures and which way the difference went.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class JobVariance:
    """One finished job, quoted at one figure and closed at another."""

    work_id: str
    summary: str
    contractor: str
    completed_on: date
    estimate: Money
    cost: Money

    @property
    def variance(self) -> Money:
        """What the job ran over by, negative when it came in under."""
        return self.cost - self.estimate

    @property
    def over(self) -> bool:
        return self.variance.cents > 0

    @property
    def share_over(self) -> float | None:
        """How far over the quote the job ran, as a fraction of the quote."""
        if self.estimate.cents <= 0:
            return None
        return self.variance.cents / self.estimate.cents


@dataclass(frozen=True, slots=True)
class WorkVarianceReport:
    period: DateRange
    rows: tuple[JobVariance, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def quoted(self) -> Money:
        return Money.sum(row.estimate for row in self.rows)

    @property
    def actual(self) -> Money:
        return Money.sum(row.cost for row in self.rows)

    @property
    def variance(self) -> Money:
        """What the period ran over by, negative when the quotes held."""
        return self.actual - self.quoted

    @property
    def over(self) -> tuple[JobVariance, ...]:
        return tuple(row for row in self.rows if row.over)

    @property
    def worst(self) -> JobVariance | None:
        """The job that ran furthest over its quote."""
        return max(self.rows, key=lambda row: row.variance.cents, default=None)

    def by_contractor(self) -> dict[str, Money]:
        """What each contractor's jobs ran over by, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.contractor] = totals.get(row.contractor, Money.zero()) + row.variance
        return dict(sorted(totals.items(), key=lambda pair: -pair[1].cents))


def build_work_variance(connection: sqlite3.Connection, period: DateRange) -> WorkVarianceReport:
    """Every job finished in the period that was quoted before it started."""
    rows = connection.execute(
        """
        SELECT id, summary, contractor, completed_on, cost_cents, estimate_cents
          FROM work_orders
         WHERE status = 'done' AND completed_on IS NOT NULL AND estimate_cents > 0
           AND completed_on >= ? AND completed_on < ?
         ORDER BY completed_on, id
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return WorkVarianceReport(
        period=period,
        rows=tuple(
            JobVariance(
                work_id=text(row, "id"),
                summary=text(row, "summary"),
                contractor=opt_text(row, "contractor") or "the yard",
                completed_on=date.fromisoformat(text(row, "completed_on")),
                estimate=Money(integer(row, "estimate_cents")),
                cost=Money(integer(row, "cost_cents")),
            )
            for row in rows
        ),
    )
