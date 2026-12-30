"""Money the marina gave up on, and why.

A write-off is a decision, not an absence: somebody looked at an invoice, decided
it would never be collected, and wrote down the reason. This report is the list
of those decisions for a period, so the year's bad debt can be read as a number
with the names behind it rather than as a gap in the receivables.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class WriteOff:
    id: str
    invoice_id: str
    invoice_number: str
    owner_name: str
    amount: Money
    reason: str
    written_on: date
    reversed_on: date | None = None
    reverse_reason: str = ""

    @property
    def standing(self) -> Money:
        """What is still given up on: a reversed decision is no longer bad debt."""
        return Money.zero() if self.reversed_on else self.amount


@dataclass(frozen=True, slots=True)
class WriteOffReport:
    period: DateRange
    rows: tuple[WriteOff, ...]

    @property
    def total(self) -> Money:
        """What was given up in the window, reversed decisions included."""
        return Money.sum(row.amount for row in self.rows)

    @property
    def standing(self) -> Money:
        """What is still given up on after the reversals recorded here."""
        return Money.sum(row.standing for row in self.rows)

    @property
    def reversed(self) -> tuple[WriteOff, ...]:
        return tuple(row for row in self.rows if row.reversed_on is not None)

    @property
    def count(self) -> int:
        return len(self.rows)

    def by_owner(self) -> dict[str, Money]:
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.owner_name] = totals.get(row.owner_name, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda pair: -pair[1].cents))


def build_write_off_report(connection: sqlite3.Connection, period: DateRange) -> WriteOffReport:
    """Every write-off recorded in the period, oldest first."""
    rows = connection.execute(
        """
        SELECT w.id AS id, w.invoice_id AS invoice_id, w.amount_cents AS amount_cents,
               w.reason AS reason, w.written_on AS written_on,
               w.reversed_on AS reversed_on, w.reverse_reason AS reverse_reason,
               i.number AS number, o.name AS owner_name
          FROM write_offs w
          JOIN invoices i ON i.id = w.invoice_id
          JOIN owners o ON o.id = coalesce(
                 (SELECT owner_id FROM contracts
                   WHERE i.subject_kind = 'contract' AND id = i.subject_id),
                 (SELECT owner_id FROM stays
                   WHERE i.subject_kind = 'stay' AND id = i.subject_id))
         WHERE w.written_on >= ? AND w.written_on < ?
         ORDER BY w.written_on, w.id
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return WriteOffReport(
        period=period,
        rows=tuple(
            WriteOff(
                id=text(row, "id"),
                invoice_id=text(row, "invoice_id"),
                invoice_number=text(row, "number"),
                owner_name=text(row, "owner_name"),
                amount=Money(integer(row, "amount_cents")),
                reason=text(row, "reason"),
                written_on=date.fromisoformat(text(row, "written_on")),
                reversed_on=None
                if opt_text(row, "reversed_on") is None
                else date.fromisoformat(opt_text(row, "reversed_on") or ""),
                reverse_reason=opt_text(row, "reverse_reason") or "",
            )
            for row in rows
        ),
    )


def write_off_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, Money, Money]]:
    """Bad debt given up and still standing at the end of each month in a window.

    A month says what was given up; the series says whether the marina is giving up more than it
    used to, which is the question a year-end asks about the receivables.
    """
    from sliphaven.periods import month_bounds

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[DateRange] = []
    for _ in range(months):
        wanted.append(month_bounds(year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    return [
        (
            period.start.strftime("%Y-%m"),
            build_write_off_report(connection, period).total,
            build_write_off_report(connection, period).standing,
        )
        for period in wanted
    ]
