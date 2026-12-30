"""Payments the marina took back, and what they left behind.

A reversal is the correction of a payment that never settled anything: a cheque that bounced, a card
charged back, a figure keyed twice. The report is the list of those corrections for a period, with
the invoice, the owner, the reason and how long the money sat on the books before it was taken back,
because a run of reversals is a question about how the desk takes money rather than about one owner.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text, text

#: The invoice's owner: a contract bills a berth and a short stay bills a boat, so the owner comes
#: from whichever subject the invoice was raised against.
_JOINS = """
          JOIN invoices i ON i.id = p.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
"""


@dataclass(frozen=True, slots=True)
class ReversedPayment:
    """One payment taken back, with the invoice it went back to owing."""

    payment_id: str
    invoice_number: str
    owner_name: str
    amount: Money
    method: str
    received_on: date
    reversed_on: date
    reason: str
    outstanding: Money

    @property
    def days_held(self) -> int:
        """How long the money sat on the books before it was taken back."""
        return (self.reversed_on - self.received_on).days

    @property
    def reopened(self) -> bool:
        """True when taking the money back put the invoice in arrears again."""
        return self.outstanding.cents > 0


@dataclass(frozen=True, slots=True)
class ReversalReport:
    period: DateRange
    rows: tuple[ReversedPayment, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def reopened(self) -> tuple[ReversedPayment, ...]:
        return tuple(row for row in self.rows if row.reopened)

    @property
    def reopened_money(self) -> Money:
        """What the marina is owed again only because the money came back."""
        return Money.sum(row.amount for row in self.reopened)

    def by_method(self) -> dict[str, Money]:
        """Reversed money per way it was paid, largest first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.method] = totals.get(row.method, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda pair: -pair[1].cents))

    @property
    def slowest(self) -> ReversedPayment | None:
        """The payment that sat longest before somebody took it back."""
        return max(self.rows, key=lambda row: row.days_held, default=None)


def build_reversal_report(connection: sqlite3.Connection, period: DateRange) -> ReversalReport:
    """Every payment taken back in the period, oldest reversal first."""
    rows = connection.execute(
        """
        SELECT p.id AS id, p.amount_cents AS amount_cents, p.method AS method,
               p.received_on AS received_on, p.reversed_on AS reversed_on,
               p.reverse_reason AS reverse_reason, i.number AS number,
               i.total_cents - i.paid_cents - i.credited_cents - i.written_off_cents
                   AS outstanding_cents,
               o.name AS owner_name
          FROM payments p
          JOIN invoices i ON i.id = p.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
         WHERE p.reversed_on IS NOT NULL
           AND p.reversed_on >= ? AND p.reversed_on < ?
         ORDER BY p.reversed_on, p.id
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return ReversalReport(
        period=period,
        rows=tuple(
            ReversedPayment(
                payment_id=text(row, "id"),
                invoice_number=text(row, "number"),
                owner_name=opt_text(row, "owner_name") or "the marina",
                amount=Money(integer(row, "amount_cents")),
                method=text(row, "method"),
                received_on=date.fromisoformat(text(row, "received_on")),
                reversed_on=date.fromisoformat(text(row, "reversed_on")),
                reason=opt_text(row, "reverse_reason") or "",
                outstanding=Money(integer(row, "outstanding_cents")),
            )
            for row in rows
        ),
    )


@dataclass(frozen=True, slots=True)
class ReversalMonth:
    """One month of the series: what came back beside what was banked in the same month."""

    label: str
    reversed_money: Money
    banked: Money
    count: int

    @property
    def share(self) -> Decimal:
        """What came back as a share of the month's takings, or nothing when nothing came in."""
        if self.banked.cents <= 0:
            return Decimal("0")
        return Decimal(self.reversed_money.cents) / Decimal(self.banked.cents)


def reversal_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[ReversalMonth]:
    """Money taken back each month beside the money banked that month, oldest first.

    A single reversal is an event; a rate that climbs says the desk is taking money it cannot keep,
    which is the question a manager asks after the second bounced cheque.
    """
    from sliphaven.domain.reports.series import labelled_months

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    series: list[ReversalMonth] = []
    for label, window in labelled_months(months, ending=ending):
        found = build_reversal_report(connection, window)
        banked = connection.execute(
            "SELECT coalesce(sum(amount_cents), 0) FROM payments"
            " WHERE received_on >= ? AND received_on < ?",
            (window.start.isoformat(), window.end.isoformat()),
        ).fetchone()
        series.append(
            ReversalMonth(
                label=label,
                reversed_money=found.total,
                banked=Money(int(banked[0]) if banked is not None else 0),
                count=found.count,
            )
        )
    return series


@dataclass(frozen=True, slots=True)
class OwnerReversals:
    """One owner's reversals in a window, and the share of what they paid that came back."""

    owner_name: str
    count: int
    taken_back: Money
    paid: Money

    @property
    def share(self) -> Decimal:
        """What came back as a share of what the owner paid in the same window."""
        if self.paid.cents <= 0:
            return Decimal("0")
        return Decimal(self.taken_back.cents) / Decimal(self.paid.cents)


def reversals_by_owner(
    connection: sqlite3.Connection, period: DateRange
) -> tuple[OwnerReversals, ...]:
    """Who the money keeps coming back from, largest amount first.

    One owner's cheque bouncing twice is a conversation about how they pay, and the share says
    whether it is a habit or an accident, so the money they paid in the window is read beside it.
    """
    found = build_reversal_report(connection, period)
    paid: dict[str, Money] = {}
    rows = connection.execute(
        """
        SELECT o.name AS owner_name, sum(p.amount_cents) AS paid_cents
          FROM payments p
          JOIN invoices i ON i.id = p.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
         WHERE p.received_on >= ? AND p.received_on < ?
         GROUP BY o.name
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    for row in rows:
        paid[text(row, "owner_name")] = Money(integer(row, "paid_cents"))
    totals: dict[str, tuple[int, Money]] = {}
    for item in found.rows:
        count, amount = totals.get(item.owner_name, (0, Money.zero()))
        totals[item.owner_name] = (count + 1, amount + item.amount)
    return tuple(
        OwnerReversals(
            owner_name=name,
            count=count,
            taken_back=amount,
            paid=paid.get(name, Money.zero()),
        )
        for name, (count, amount) in sorted(totals.items(), key=lambda pair: -pair[1][1].cents)
    )
