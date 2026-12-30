"""Money the marina handed back, and why it handed it back.

The takings report says what came in; this says what went out again. The office needs both
before it can call a month closed, and it needs the reasons grouped: a season with the same
refund every week is a berth that should not have been sold, not a run of bad luck.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.domain.reports.series import month_windows
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class RefundRow:
    """One refund as the office reads it: who, which bill, how much, and why."""

    refunded_on: date
    invoice_number: str
    owner_name: str
    amount: Money
    method: str
    reason: str


@dataclass(frozen=True, slots=True)
class RefundReport:
    period: DateRange
    rows: tuple[RefundRow, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    @property
    def owners(self) -> int:
        return len({row.owner_name for row in self.rows})

    def by_method(self) -> dict[str, Money]:
        """What went back through each channel, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.method] = totals.get(row.method, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda item: (-item[1].cents, item[0])))

    def by_reason(self) -> dict[str, Money]:
        """What each reason cost, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.reason] = totals.get(row.reason, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda item: (-item[1].cents, item[0])))


def build_refunds(connection: sqlite3.Connection, period: DateRange) -> RefundReport:
    """Read the refunds handed back inside a window, newest first."""
    rows = connection.execute(
        """
        SELECT r.refunded_on, r.amount_cents, r.method, r.reason,
               i.number AS invoice_number, o.name AS owner_name
          FROM refunds r
          JOIN invoices i ON i.id = r.invoice_id
          LEFT JOIN contracts c
                 ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s
                 ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
         WHERE r.refunded_on BETWEEN ? AND ?
         ORDER BY r.refunded_on DESC, r.id
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return RefundReport(
        period=period,
        rows=tuple(
            RefundRow(
                refunded_on=date.fromisoformat(text(row, "refunded_on")),
                invoice_number=text(row, "invoice_number"),
                owner_name=text(row, "owner_name") if row["owner_name"] else "unknown owner",
                amount=Money(integer(row, "amount_cents")),
                method=text(row, "method"),
                reason=text(row, "reason"),
            )
            for row in rows
        ),
    )


def refund_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, RefundReport]]:
    """Refunds repeated backwards from a month, oldest first.

    A month says what went back; the series says whether the marina is giving more back than it used
    to, which is a question about the berths rather than about the owners.
    """
    wanted = month_windows(months, ending=ending)
    return [
        (period.start.strftime("%Y-%m"), build_refunds(connection, period)) for period in wanted
    ]
