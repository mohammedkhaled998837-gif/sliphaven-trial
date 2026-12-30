"""What the marina gave away this month, and what share of the bill it was.

A waiver here, a credit note there, a write-off at the end of the season: each of them is a
decision somebody made for a reason, and each has its own report. Nobody adds them up. This does:
the four ways money leaves a bill without being paid, the total, and what share of the month's
billing that is. A marina giving away a tenth of its revenue needs to know it before the review.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer

#: The four ways a bill is reduced without anybody paying it.
KINDS = ("fee waivers", "credit notes", "write-offs", "reversed payments")


@dataclass(frozen=True, slots=True)
class Leakage:
    """What one month gave away, by kind, against what it billed."""

    period: DateRange
    given: dict[str, Money]
    billed: Money

    @property
    def total(self) -> Money:
        return Money.sum(self.given.get(kind, Money.zero()) for kind in KINDS)

    @property
    def net(self) -> Money:
        """What the month billed with the money given away taken off it."""
        return self.billed - self.total

    @property
    def share(self) -> Decimal:
        """How much of the billing the giveaways come to, as a fraction of one."""
        if self.billed.is_zero:
            return Decimal(0)
        return (Decimal(self.total.cents) / Decimal(self.billed.cents)).quantize(Decimal("0.001"))

    @property
    def worst(self) -> str | None:
        """The kind that took the most off the month, or nothing when the month gave nothing."""
        taken = {kind: amount for kind, amount in self.given.items() if not amount.is_zero}
        if not taken:
            return None
        return max(taken, key=lambda kind: taken[kind].cents)


def _cents(connection: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> Money:
    row = connection.execute(sql, params).fetchone()
    return Money(integer(row, "cents") if row is not None else 0)


def build_leakage(connection: sqlite3.Connection, *, period: DateRange) -> Leakage:
    """What a month gave away, by kind, against the bills it raised."""
    start = period.start.isoformat()
    end = period.end.isoformat()
    given = {
        "fee waivers": _cents(
            connection,
            "SELECT COALESCE(SUM(waived_cents), 0) AS cents FROM invoice_late_fees"
            " WHERE waived_on IS NOT NULL AND waived_on >= ? AND waived_on < ?",
            (start, end),
        ),
        "credit notes": _cents(
            connection,
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM credit_notes"
            " WHERE issued_on >= ? AND issued_on < ?",
            (start, end),
        ),
        "write-offs": _cents(
            connection,
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM write_offs"
            " WHERE written_on >= ? AND written_on < ?",
            (start, end),
        ),
        "reversed payments": _cents(
            connection,
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM payments"
            " WHERE reversed_on IS NOT NULL AND reversed_on >= ? AND reversed_on < ?",
            (start, end),
        ),
    }
    billed = _cents(
        connection,
        "SELECT COALESCE(SUM(total_cents), 0) AS cents FROM invoices"
        " WHERE status <> 'void' AND period_start >= ? AND period_start < ?",
        (start, end),
    )
    return Leakage(period=period, given=given, billed=billed)


def months_with_leakage(
    connection: sqlite3.Connection, *, since: date, until: date
) -> list[tuple[str, Money]]:
    """Every month in the window that gave something away, oldest first."""
    rows = connection.execute(
        """
        SELECT substr(day, 1, 7) AS month, SUM(cents) AS cents FROM (
            SELECT waived_on AS day, waived_cents AS cents FROM invoice_late_fees
             WHERE waived_on IS NOT NULL
            UNION ALL
            SELECT issued_on, amount_cents FROM credit_notes
            UNION ALL
            SELECT written_on, amount_cents FROM write_offs
            UNION ALL
            SELECT reversed_on, amount_cents FROM payments WHERE reversed_on IS NOT NULL
        )
         WHERE day >= ? AND day < ?
         GROUP BY month
         ORDER BY month
        """,
        (since.isoformat(), until.isoformat()),
    ).fetchall()
    return [(str(row["month"]), Money(int(row["cents"]))) for row in rows]
