"""Giving money back to an owner.

A refund is not a credit note and not a write-off. A credit note says the marina
charged too much and reduces the bill; a write-off says the marina will never see
the money and gives up on the debt. A refund says the marina has the money in hand
and is handing it back, which is the only one of the three that moves cash out.

The rule is arithmetic the office can check: a refund cannot exceed what the
invoice has taken, and the total refunded on an invoice can never exceed its
payments. What the invoice owes goes back up by the same amount, because the work
was billed and is no longer paid for.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice, Refund
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.refunds import RefundRepository

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class Refunded:
    """The refund, and the invoice as it stands once the money has gone back."""

    refund: Refund
    invoice: Invoice

    @property
    def amount(self) -> Money:
        return self.refund.amount


def refund_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    amount: Money,
    method: str,
    reason: str,
    on: date,
    actor: str,
    payment_id: str | None = None,
) -> Refunded:
    """Hand money back against an invoice that has taken it."""
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a refund needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    if on > clock.today():
        raise ValidationError("a refund cannot be dated after today", given=on.isoformat())
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        refunds = RefundRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if payment_id:
            from sliphaven.domain.receipts import build_receipt

            receipt = build_receipt(connection, clock, payment_id)
            if receipt.invoice.id != invoice.id or amount > receipt.available:
                raise RuleViolation(
                    f"check payment receipt --payment {payment_id} for the available excess",
                    invoice=invoice.number,
                    available_cents=receipt.available.cents,
                )
        already = refunds.total_for_invoice(invoice.id)
        cash = connection.execute(
            "SELECT coalesce(sum(amount_cents),0) FROM payments WHERE invoice_id=? "
            "AND reversed_on IS NULL",
            (invoice.id,),
        ).fetchone()[0]
        if amount > invoice.paid or already.cents + amount.cents > cash:
            raise RuleViolation(
                "that invoice has not taken that much",
                invoice=invoice.number,
                paid_cents=invoice.paid.cents,
                refunded_cents=already.cents,
                given_cents=amount.cents,
            )
        refund = refunds.record(
            invoice_id=invoice.id,
            amount=amount,
            method=method,
            reason=clean,
            refunded_on=on,
            actor=actor,
        )
        if payment_id:
            connection.execute(
                "UPDATE refunds SET payment_id=? WHERE id=?", (payment_id, refund.id)
            )
        updated = invoices.get(invoice.id)
    return Refunded(refund=refund, invoice=updated)
