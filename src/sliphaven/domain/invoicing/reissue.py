"""Raising the same invoice again after the first one was voided.

The office voids an invoice because the rate was wrong, the period was wrong, or the wrong boat was
billed, then has to raise the same month again. Doing it by hand is how a line gets left off: the
berth fee goes back on and the power does not, and the owner is the one who notices.

So the replacement carries the original's subject, period and lines, at the amounts the original
charged rather than at today's tariff. A reissue is the same bill written again, not a re-pricing:
the office fixes what was wrong and the money it adds up to is the money the owner was already told.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import post_invoice
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository


@dataclass(frozen=True, slots=True)
class Reissued:
    """The invoice that went back out, and the void one it replaced."""

    original: Invoice
    replacement: Invoice
    lines: int

    @property
    def difference(self) -> object:
        """How the replacement's total sits against the one it replaced."""
        return self.replacement.total - self.original.total


def reissue_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    reason: str,
    actor: str,
    issue: bool = True,
) -> Reissued:
    """Raise the same invoice again, with the lines the void one carried."""
    invoices = InvoiceRepository(connection, clock)
    original = invoices.get(invoice_id)
    if original.status is not InvoiceStatus.VOID:
        raise ConflictError(
            "only a void invoice is raised again; void this one first",
            invoice=original.number,
            status=original.status.value,
        )
    clean_reason = reason.strip()
    if not clean_reason:
        raise ValidationError("reissuing needs the reason the first one was voided")
    lines = _same_lines(invoices, original)
    if not lines:
        raise ValidationError(
            "the void invoice has no lines to raise again", invoice=original.number
        )
    with transaction(connection):
        replacement = invoices.create(
            subject_kind=original.subject_kind,
            subject_id=original.subject_id,
            period=original.period,
            lines=lines,
            issue=issue,
            actor=actor,
        )
        connection.execute(
            "UPDATE invoices SET terms=(SELECT terms FROM invoices WHERE id=?) WHERE id=?",
            (original.id, replacement.id),
        )
        if issue:
            post_invoice(
                LedgerRepository(connection, clock), invoice_number=replacement.number, lines=lines
            )
    return Reissued(original=original, replacement=replacement, lines=len(lines))


def _same_lines(invoices: InvoiceRepository, original: Invoice) -> list[ChargeLine]:
    """The original's lines, at the amounts it charged rather than at today's tariff."""
    return [
        ChargeLine(
            kind=line.kind,
            description=line.description,
            quantity_milli=line.quantity_milli,
            unit_amount=line.unit_amount,
            stated_amount=line.amount,
        )
        for line in invoices.lines_for(original.id)
    ]


def issue_draft(
    connection: sqlite3.Connection, clock: Clock, record: Invoice, actor: str
) -> Invoice:
    """Issuing the draft and its receivable is one transaction."""
    invoices = InvoiceRepository(connection, clock)
    with transaction(connection):
        updated = invoices.issue(record.id, actor=actor)
        post_invoice(
            LedgerRepository(connection, clock),
            invoice_number=record.number,
            lines=_same_lines(invoices, record),
        )
        return updated
