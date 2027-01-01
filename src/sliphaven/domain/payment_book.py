"""What the desk took over a stretch of days.

The drawer is reconciled by day and by method, not by invoice: the office counts what
came in and has to show the total it is banking. This reads the payments in a closed
range, keeps them in the order they were received, and adds up what they come to, so the
total on the screen is the sum of the rows above it rather than a second calculation.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, replace
from datetime import date

from sliphaven.cli.kit import table
from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Payment
from sliphaven.store.repositories.payments import PaymentRepository

#: A desk reconciles a day, a week or a month; a wider window is a report, not a drawer.
WIDEST_DAYS = 400


@dataclass(frozen=True, slots=True)
class PaymentBook:
    """The payments taken in a range, and what they add up to."""

    start: date
    end: date
    method: str | None
    payments: tuple[Payment, ...]
    reversals: tuple[Payment, ...] = ()

    @property
    def total(self) -> Money:
        return Money.sum(payment.amount for payment in self.payments)

    @property
    def reversed_total(self) -> Money:
        """What the desk took in the range and the marina later had to give back."""
        return Money.sum(payment.amount for payment in self.reversals)

    @property
    def net(self) -> Money:
        """What the range is worth once the money that came back is off it."""
        return self.total - self.reversed_total

    @property
    def kept(self) -> tuple[Payment, ...]:
        """The payments still standing, which is what a paying-in slip is written from."""
        return tuple(payment for payment in self.payments if not payment.reversed)

    @property
    def by_method(self) -> dict[str, Money]:
        """The total per method, so each column of the drawer can be counted."""
        return _totals_by_method(self.payments)

    def kept_by_method(self) -> dict[str, Money]:
        """The money still standing per method: the drawer minus what was taken back."""
        totals = self.by_method
        for reversal in self.reversals:
            method = reversal.method
            totals[method] = totals.get(method, Money.zero()) - reversal.amount
        return {name: amount for name, amount in totals.items() if not amount.is_zero}


def _totals_by_method(payments: tuple[Payment, ...]) -> dict[str, Money]:
    """Add up payments per method, in the order the methods first appear."""
    methods = sorted({payment.method for payment in payments})
    return {
        method: Money.sum(payment.amount for payment in payments if payment.method == method)
        for method in methods
    }


def read_book(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
    method: str | None = None,
) -> PaymentBook:
    """Read the payments a range of days holds."""
    if (end - start).days > WIDEST_DAYS:
        raise ValidationError(
            "that is too wide a stretch for a drawer; use a report instead",
            given=f"{(end - start).days} days",
            widest=WIDEST_DAYS,
        )
    clean = None if method is None else method.strip() or None
    payments = PaymentRepository(connection, clock).list_between(start, end, method=clean)
    reversals = PaymentRepository(connection, clock).reversed_between(start, end)
    return PaymentBook(
        start=start,
        end=end,
        method=clean,
        payments=tuple(
            replace(p, reversed_on=None, reverse_reason="")
            if p.reversed_on and p.reversed_on > end
            else p
            for p in payments
        ),
        reversals=tuple(p for p in reversals if not clean or p.method == clean),
    )


def book_lines(book: PaymentBook) -> list[str]:
    """The book as a small table plus the lines the desk writes in the paying-in slip."""
    header = ["received", "invoice", "method", "amount", "reference", "taken back"]
    rows = [
        [
            payment.received_on.isoformat(),
            payment.invoice_id,
            payment.method,
            str(payment.amount),
            payment.reference or "",
            payment.reversed_on.isoformat() if payment.reversed_on else "",
        ]
        for payment in book.payments
    ]
    lines = [table(header, rows)] if rows else ["no payments in that range"]
    lines.append(f"total {book.total} over {len(book.payments)} payments")
    for method, amount in book.by_method.items():
        lines.append(f"  {method}: {amount}")
    if book.reversed_total.cents > 0:
        lines.append(f"taken back {book.reversed_total}; {book.net} kept")
        for method, amount in book.kept_by_method().items():
            lines.append(f"  {method} kept: {amount}")
    return lines
