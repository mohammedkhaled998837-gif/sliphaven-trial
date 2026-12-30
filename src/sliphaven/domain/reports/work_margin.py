"""What the marina made on the work it passed on, month by month.

A job costs what the contractor charges and earns what the owner is billed for it. The margin is the
difference, and it is the only place the marina's own labour is visible: a season of jobs billed at
cost says the yard is being run as a favour, and a season of jobs at a wide margin says owners are
paying for the convenience.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class BilledJob:
    """One job that reached an invoice, with what it cost and what it was charged at."""

    work_id: str
    summary: str
    contractor: str
    billed_on: date
    cost: Money
    charged: Money

    @property
    def margin(self) -> Money:
        return self.charged - self.cost


@dataclass(frozen=True, slots=True)
class WorkMargin:
    period: DateRange
    rows: tuple[BilledJob, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def charged(self) -> Money:
        return Money.sum(row.charged for row in self.rows)

    @property
    def cost(self) -> Money:
        return Money.sum(row.cost for row in self.rows)

    @property
    def margin(self) -> Money:
        """What the marina kept on the work it passed on."""
        return self.charged - self.cost

    def by_contractor(self) -> dict[str, tuple[Money, Money]]:
        """Cost and charge per contractor, largest charge first."""
        totals: dict[str, tuple[Money, Money]] = {}
        for row in self.rows:
            cost, charged = totals.get(row.contractor, (Money.zero(), Money.zero()))
            totals[row.contractor] = (cost + row.cost, charged + row.charged)
        return dict(sorted(totals.items(), key=lambda pair: -pair[1][1].cents))


def build_work_margin(connection: sqlite3.Connection, period: DateRange) -> WorkMargin:
    """Every job billed in the period, oldest bill first."""
    rows = connection.execute(
        """
        SELECT id, summary, contractor, billed_on, cost_cents, billed_cents
          FROM work_orders
         WHERE billed_cents > 0 AND billed_on IS NOT NULL
           AND billed_on >= ? AND billed_on < ?
         ORDER BY billed_on, id
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return WorkMargin(
        period=period,
        rows=tuple(
            BilledJob(
                work_id=text(row, "id"),
                summary=text(row, "summary"),
                contractor=opt_text(row, "contractor") or "the yard",
                billed_on=date.fromisoformat(text(row, "billed_on")),
                cost=Money(integer(row, "cost_cents")),
                charged=Money(integer(row, "billed_cents")),
            )
            for row in rows
        ),
    )
