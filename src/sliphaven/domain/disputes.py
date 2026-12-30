"""An invoice the owner says is wrong.

A disputed invoice is not a write-off and not a void: the bill stands, and the
office is looking into it. What changes is what the marina does while it looks:
no late fee accrues, and no reminder goes out, because charging a penalty for not
paying a bill the office is already checking is the kind of mistake an owner
remembers. Lifting the dispute puts the invoice back exactly as it was, so a
dispute that turns out to be nothing costs the marina nothing but the wait.

The reason is required. "Disputed" with no reason is a state nobody can act on,
and the audit trail has to say what the office was told.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class Dispute:
    """The invoice as it now stands, and what the office was told about it."""

    invoice: Invoice
    reason: str
    on: date

    @property
    def lifted(self) -> bool:
        return not self.invoice.disputed


def dispute_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    reason: str,
    on: date,
    actor: str,
) -> Dispute:
    """Stop the fees and the chasing on one invoice until it is looked into."""
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a dispute needs a reason somebody can act on",
            given=clean,
            shortest=MIN_REASON,
        )
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.status is InvoiceStatus.DRAFT:
            raise RuleViolation(
                "a draft invoice is not a bill yet; correct it instead",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        if invoice.status is InvoiceStatus.VOID:
            raise ConflictError("that invoice is void", invoice=invoice.number)
        if invoice.disputed:
            raise ConflictError(
                "that invoice is already disputed",
                invoice=invoice.number,
                disputed_on=invoice.disputed_on.isoformat() if invoice.disputed_on else "",
            )
        marked = invoices.mark_disputed(invoice.id, reason=clean, on=on, actor=actor)
    return Dispute(invoice=marked, reason=clean, on=on)


def lift_dispute(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    actor: str,
    resolution: str = "",
    on: date | None = None,
) -> Dispute:
    """Put the invoice back to being an ordinary debt, keeping how the query was answered.

    The answer is what the office will want the next time the same bill is queried, and the
    day it was given is what tells an owner how long they waited.
    """
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if not invoice.disputed:
            raise ConflictError("that invoice is not disputed", invoice=invoice.number)
        reason = invoice.dispute_reason
        raised = invoice.disputed_on or date.min
        lifted = on or max(clock.today(), raised)
        if lifted < raised:
            raise ValidationError(
                "a dispute cannot be answered before it was raised",
                raised=raised.isoformat(),
                given=lifted.isoformat(),
            )
        cleared = invoices.clear_dispute(invoice.id, actor=actor, resolution=resolution, on=lifted)
    return Dispute(invoice=cleared, reason=reason, on=raised)


def require_undisputed(invoice: Invoice) -> None:
    """Refuse to charge or chase an invoice the office is already looking into."""
    if invoice.disputed:
        raise ConflictError(
            "that invoice is disputed; settle the dispute first",
            invoice=invoice.number,
            reason=invoice.dispute_reason,
        )
