"""The slip the desk hands an owner when money is taken.

A receipt is not a statement and not an invoice: it answers the one question somebody
standing at the counter asks, which is what did I just pay and what do I still owe. It
reads the payment, the invoice it settled and the balance the invoice carries now, so
the figure on the slip is the figure the office would see a second later.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice, Payment
from sliphaven.store.repositories.common import text
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository


@dataclass(frozen=True, slots=True)
class Receipt:
    """One payment, the bill it settled, and where that bill stands now."""

    payment: Payment
    invoice: Invoice
    owner_name: str
    outstanding_after: Money

    @property
    def settled_in_full(self) -> bool:
        return self.outstanding_after.is_zero


def _owner_of(connection: sqlite3.Connection, invoice: Invoice) -> str:
    row = connection.execute(
        "SELECT o.name AS owner_name FROM contracts c JOIN owners o ON o.id = c.owner_id"
        " WHERE ? = 'contract' AND c.id = ?"
        " UNION ALL "
        "SELECT o.name AS owner_name FROM stays s JOIN owners o ON o.id = s.owner_id"
        " WHERE ? = 'stay' AND s.id = ?",
        (invoice.subject_kind, invoice.subject_id, invoice.subject_kind, invoice.subject_id),
    ).fetchone()
    return "unknown owner" if row is None else text(row, "owner_name")


def build_receipt(connection: sqlite3.Connection, clock: Clock, payment_id: str) -> Receipt:
    """Read one payment back as the slip the desk hands over."""
    payment = PaymentRepository(connection, clock).get(payment_id)
    invoice = InvoiceRepository(connection, clock).get(payment.invoice_id)
    return Receipt(
        payment=payment,
        invoice=invoice,
        owner_name=_owner_of(connection, invoice),
        outstanding_after=invoice.outstanding,
    )


def receipt_text(receipt: Receipt) -> str:
    """The slip as plain lines, in the order a person reads them."""
    lines = [
        f"receipt for {receipt.owner_name}",
        f"  invoice   {receipt.invoice.number}",
        f"  received  {receipt.payment.amount} by {receipt.payment.method}"
        f" on {receipt.payment.received_on.isoformat()}",
    ]
    if receipt.payment.reference:
        lines.append(f"  reference {receipt.payment.reference}")
    lines.append(
        "  balance   "
        + ("nothing owed" if receipt.settled_in_full else f"{receipt.outstanding_after} still owed")
    )
    return "\n".join(lines)
