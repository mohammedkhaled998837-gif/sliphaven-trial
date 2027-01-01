"""Taking back a payment the marina never really had.

A cheque bounces, a card is charged back, a figure is keyed twice. Each of those leaves an invoice
reading settled against money that is not in the account. The correction is not a deletion: the
payment row stays with the day and the reason beside it, the invoice owes the amount again, and the
cash book loses it in the same write, so the desk can answer both what was banked and why it moved.

Two things are refused. A payment that was already taken back cannot be taken back twice, and a
payment whose money has already gone back to the owner cannot be reversed, because the marina would
be claiming cash it handed over.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice, Payment
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.refunds import RefundRepository

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class Reversal:
    """The payment as it now stands, and the invoice it went back to owing."""

    payment: Payment
    invoice: Invoice

    @property
    def amount(self) -> Money:
        return self.payment.amount

    @property
    def reopened(self) -> bool:
        """True when the reversal put an invoice back on the money it had already closed."""
        return self.invoice.outstanding.cents > 0


def reverse_payment(
    connection: sqlite3.Connection,
    clock: Clock,
    payment_id: str,
    *,
    reason: str,
    on: date,
    actor: str,
) -> Reversal:
    """Take one payment back and hand the invoice its money again."""
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a reversal needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    if on > clock.today():
        raise ValidationError("a reversal cannot be dated after today", given=on.isoformat())
    with transaction(connection):
        payments = PaymentRepository(connection, clock)
        invoice = InvoiceRepository(connection, clock)
        refunds = RefundRepository(connection, clock)
        payment = payments.get(payment_id)
        if payment.reversed:
            raise ConflictError("that payment has already been reversed", payment=payment.id)
        held = invoice.get(payment.invoice_id)
        returned = refunds.total_for_invoice(held.id)
        if returned.cents > 0 and (
            payment.amount > held.paid
            or connection.execute(
                "SELECT 1 FROM refunds WHERE payment_id=?", (payment.id,)
            ).fetchone()
            is not None
        ):
            raise RuleViolation(
                "money already went back to the owner on that invoice",
                invoice=held.number,
                refunded_cents=returned.cents,
                given_cents=payment.amount.cents,
            )
        if payment.amount > held.paid:
            raise RuleViolation(
                "that invoice never took that much",
                invoice=held.number,
                paid_cents=held.paid.cents,
                given_cents=payment.amount.cents,
            )
        taken_back = payments.reverse(payment.id, on=on, reason=clean, actor=actor)
        after = invoice.get(held.id)
    return Reversal(payment=taken_back, invoice=after)


@dataclass(frozen=True, slots=True)
class ReversedBatch:
    """Every payment a returned cheque batch took back, and what it came to."""

    reference: str
    reversals: tuple[Reversal, ...]

    @property
    def count(self) -> int:
        return len(self.reversals)

    @property
    def total(self) -> Money:
        return Money.sum(item.amount for item in self.reversals)

    @property
    def invoices(self) -> tuple[str, ...]:
        """The invoices that owe money again, in the order they were taken back."""
        return tuple(item.invoice.number for item in self.reversals)


def reverse_batch(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    reference: str,
    reason: str,
    on: date,
    actor: str,
) -> ReversedBatch:
    """Take back every payment on one reference, which is what a returned cheque batch is.

    A bank hands back a whole deposit slip, not one cheque, so the office needs the same event as a
    single reversal per payment: each invoice owes its money again and each correction keeps its own
    row. A batch where every payment was already taken back is refused rather than reported as done.
    """
    clean = reference.strip()
    if not clean:
        raise ValidationError("a batch needs the reference the bank handed back")
    payments = PaymentRepository(connection, clock)
    held = [
        payment
        for payment in payments.with_reference(clean)
        if not payment.reversed and payment.received_on <= on
    ]
    if not held:
        raise ConflictError("no payment still stands on that reference", reference=clean)
    return ReversedBatch(
        reference=clean,
        reversals=tuple(
            reverse_payment(connection, clock, payment.id, reason=reason, on=on, actor=actor)
            for payment in held
        ),
    )
