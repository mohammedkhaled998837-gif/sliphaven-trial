"""How long owners take to pay, month of issue by month of issue.

Collection says how much of a month's billing came in. This says how fast: the days between the day
an invoice was issued and the day it was settled, so a marina that is being paid the same amount
later and later can see it before the arrears figure moves.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.domain.reports.series import labelled_months
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text

_SETTLED = (
    "SELECT i.id AS invoice_id, i.issued_on, i.total_cents, "
    "       i.paid_cents + i.credited_cents + i.written_off_cents AS settled_cents, "
    "       (SELECT max(p.received_on) FROM payments p WHERE p.invoice_id = i.id) AS last_paid_on "
    "FROM invoices i "
    "WHERE i.status = 'issued' AND i.issued_on >= ? AND i.issued_on < ?"
)


@dataclass(frozen=True, slots=True)
class SpeedMonth:
    """One month's invoices and how quickly they were settled."""

    month: str
    invoices: int
    settled: int
    days_to_pay: int
    unpaid: Money

    @property
    def average_days(self) -> Decimal:
        """The average days an invoice took, over the ones that were settled."""
        if self.settled <= 0:
            return Decimal(0)
        return (Decimal(self.days_to_pay) / Decimal(self.settled)).quantize(Decimal("0.1"))


@dataclass(frozen=True, slots=True)
class SpeedReport:
    months: tuple[SpeedMonth, ...]

    @property
    def average_days(self) -> Decimal:
        settled = sum(row.settled for row in self.months)
        if settled <= 0:
            return Decimal(0)
        return (Decimal(sum(row.days_to_pay for row in self.months)) / Decimal(settled)).quantize(
            Decimal("0.1")
        )

    @property
    def unpaid(self) -> Money:
        return Money.sum(row.unpaid for row in self.months)


def _month_speed(connection: sqlite3.Connection, label: str, window: DateRange) -> SpeedMonth:
    rows = connection.execute(
        _SETTLED, (window.start.isoformat(), window.end.isoformat())
    ).fetchall()
    settled = 0
    days = 0
    unpaid = Money.zero()
    for row in rows:
        total = integer(row, "total_cents")
        done = integer(row, "settled_cents")
        if done < total:
            unpaid += Money(total - done)
            continue
        issued_on = opt_text(row, "issued_on")
        last_paid_on = opt_text(row, "last_paid_on")
        if issued_on is None or last_paid_on is None:
            continue
        settled += 1
        days += max(0, (date.fromisoformat(last_paid_on) - date.fromisoformat(issued_on)).days)
    return SpeedMonth(
        month=label,
        invoices=len(rows),
        settled=settled,
        days_to_pay=days,
        unpaid=unpaid,
    )


def build_speed_report(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> SpeedReport:
    """Payment speed for each month of issue, oldest first."""
    return SpeedReport(
        months=tuple(
            _month_speed(connection, label, window)
            for label, window in labelled_months(months, ending=ending)
        )
    )
