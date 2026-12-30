"""Money the marina took off a bill, and why.

A credit note is not a write-off and not a refund: the debt is reduced before anybody pays it, and
the reason is the whole story. This reads the notes raised inside a window, grouped by the reason
the office typed, so a marina that keeps crediting the same thing is told what it keeps giving away.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text

_NOTES = (
    "SELECT n.id, n.number, n.invoice_id, n.amount_cents, n.reason, n.issued_on, "
    "       i.number AS invoice_number, o.name AS owner_name "
    "FROM credit_notes n "
    "JOIN invoices i ON i.id = n.invoice_id "
    "LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id "
    "LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id "
    "LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id) "
    "WHERE n.issued_on >= ? AND n.issued_on < ? "
    "ORDER BY n.issued_on, n.number"
)


@dataclass(frozen=True, slots=True)
class CreditNote:
    """One note taken off a bill."""

    id: str
    number: str
    invoice_number: str
    owner_name: str
    amount: Money
    reason: str
    issued_on: date


@dataclass(frozen=True, slots=True)
class CreditNoteReport:
    period: DateRange
    rows: tuple[CreditNote, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    def by_reason(self) -> dict[str, Money]:
        """What each reason the office typed came to, biggest first."""
        found: dict[str, Money] = {}
        for row in self.rows:
            found[row.reason] = found.get(row.reason, Money.zero()) + row.amount
        return dict(sorted(found.items(), key=lambda item: -item[1].cents))


def build_credit_note_report(connection: sqlite3.Connection, period: DateRange) -> CreditNoteReport:
    """Every credit note raised inside the window, oldest first."""
    rows = connection.execute(_NOTES, (period.start.isoformat(), period.end.isoformat())).fetchall()
    return CreditNoteReport(
        period=period,
        rows=tuple(
            CreditNote(
                id=text(row, "id"),
                number=text(row, "number"),
                invoice_number=text(row, "invoice_number"),
                owner_name=text(row, "owner_name") or "-",
                amount=Money(integer(row, "amount_cents")),
                reason=text(row, "reason"),
                issued_on=date.fromisoformat(text(row, "issued_on")),
            )
            for row in rows
        ),
    )
