"""Repairs the marina paid for and never asked anybody to cover.

A job is closed with what the contractor charged, and the money leaves the marina's account then. It
comes back only when somebody bills the owner, and the jobs that were never billed are the quietest
loss in the book: no invoice, no reminder, no arrears list. This report is those jobs, oldest first,
with what is at stake.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class UnbilledJob:
    """One finished job whose cost never reached an invoice."""

    work_id: str
    summary: str
    contractor: str
    completed_on: date
    cost: Money
    where: str

    @property
    def days_waiting(self) -> int:
        """How long the marina has carried the cost."""
        return (date.today() - self.completed_on).days


@dataclass(frozen=True, slots=True)
class UnbilledWorkReport:
    as_of: date
    rows: tuple[UnbilledJob, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def total(self) -> Money:
        """What the marina has paid out and not billed."""
        return Money.sum(row.cost for row in self.rows)

    def by_contractor(self) -> dict[str, Money]:
        """What is at stake per contractor, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.contractor] = totals.get(row.contractor, Money.zero()) + row.cost
        return dict(sorted(totals.items(), key=lambda pair: -pair[1].cents))

    @property
    def oldest(self) -> UnbilledJob | None:
        return self.rows[0] if self.rows else None


def build_unbilled_work(connection: sqlite3.Connection, *, as_of: date) -> UnbilledWorkReport:
    """Finished jobs with a cost that no invoice has been charged for."""
    rows = connection.execute(
        """
        SELECT w.id AS id, w.summary AS summary, w.contractor AS contractor,
               w.completed_on AS completed_on, w.cost_cents AS cost_cents,
               b.code AS berth_code, d.code AS dock_code
          FROM work_orders w
          LEFT JOIN berths b ON b.id = w.berth_id
          LEFT JOIN docks d ON d.id = w.dock_id
         WHERE w.status = 'done' AND w.cost_cents > 0 AND (w.billed_cents = 0 OR w.billed_on>?)
           AND w.completed_on IS NOT NULL AND w.completed_on <= ?
         ORDER BY w.completed_on, w.id
        """,
        (as_of.isoformat(),) * 2,
    ).fetchall()
    return UnbilledWorkReport(
        as_of=as_of,
        rows=tuple(
            UnbilledJob(
                work_id=text(row, "id"),
                summary=text(row, "summary"),
                contractor=opt_text(row, "contractor") or "the yard",
                completed_on=date.fromisoformat(text(row, "completed_on")),
                cost=Money(integer(row, "cost_cents")),
                where=opt_text(row, "berth_code") or opt_text(row, "dock_code") or "marina",
            )
            for row in rows
        ),
    )
