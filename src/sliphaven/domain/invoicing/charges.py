"""Adding a charge to an invoice that has already gone out.

Some money is not in the tariff: a broken cleat, a lost key, a night in a berth the
boat was not booked into. The office has to put it on the bill it belongs to, with a
reason on the record and the right revenue account behind it, so a report can say what
the marina actually earned rather than what the tariff expected.

A charge is not a credit and not a fee. It raises what the invoice owes and posts to
the revenue account for its kind, in one transaction, so the invoice and the ledger
never disagree about what was billed.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import REVENUE_BY_KIND
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import Account, ChargeKind, InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

#: The kinds an office may add by hand. A late fee has its own command and its own
#: arithmetic, and a discount reduces rather than charges, so neither is here.
MANUAL_KINDS: tuple[ChargeKind, ...] = (
    ChargeKind.BERTH,
    ChargeKind.POWER,
    ChargeKind.WATER,
    ChargeKind.LIVEABOARD,
    ChargeKind.LATE_DEPARTURE,
    ChargeKind.ADJUSTMENT,
)

MIN_DESCRIPTION = 4


@dataclass(frozen=True, slots=True)
class AddedCharge:
    """The invoice as it stands, and what was put on it."""

    invoice: Invoice
    kind: ChargeKind
    description: str
    amount: Money
    on: date


def _last_reversal(connection: sqlite3.Connection, invoice: Invoice) -> date | None:
    """A replacement belongs on or after the day the old entry was taken off."""
    row = connection.execute(
        "SELECT max(day) FROM ("
        " SELECT issued_on AS day FROM credit_notes WHERE invoice_id=? AND charge_reversal=1"
        " UNION ALL SELECT ? WHERE EXISTS (SELECT 1 FROM invoices WHERE subject_id=? "
        " AND subject_kind=? AND period_start=? AND status='void' "
        "AND nullif(issued_on,'') IS NOT NULL))",
        (
            invoice.id,
            invoice.issued_on.isoformat() if invoice.issued_on else None,
            invoice.subject_id,
            invoice.subject_kind,
            invoice.period.start.isoformat(),
        ),
    ).fetchone()
    return date.fromisoformat(row[0]) if row[0] else None


def add_charge(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    *,
    kind: ChargeKind,
    description: str,
    amount: Money,
    on: date,
    actor: str,
    metered: int | None = None,
) -> AddedCharge:
    """Put one manual charge on an issued invoice, and post it to its revenue."""
    if kind not in MANUAL_KINDS:
        raise ValidationError(
            "that kind of charge has its own command",
            given=kind.value,
            known=", ".join(item.value for item in MANUAL_KINDS),
        )
    clean = description.strip()
    if len(clean) < MIN_DESCRIPTION:
        raise ValidationError(
            "a charge needs a description somebody can act on",
            given=clean,
            shortest=MIN_DESCRIPTION,
        )
    if amount.cents <= 0:
        raise ValidationError("a charge has to be positive", given=str(amount))
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can take another charge",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        earliest = _last_reversal(connection, invoice) if metered is None else None
        if earliest and on < earliest:
            raise ConflictError(
                f"replacement cannot precede {earliest}. Use invoice charge --invoice "
                f'{invoice.number} --kind {kind.value} --description "{clean}" '
                f"--amount {amount} --on {earliest}"
            )
        if invoice.disputed:
            raise ConflictError(
                "that invoice is disputed; settle the dispute before adding to it",
                invoice=invoice.number,
                reason=invoice.dispute_reason,
            )
        updated = invoices.add_charge_line(
            invoice.id,
            kind=kind,
            description=clean,
            amount=amount,
            actor=actor,
            on=on,
            metered=metered,
        )
        LedgerRepository(connection, clock).post(
            (
                LedgerEntryInput(Account.RECEIVABLE, debit=amount),
                LedgerEntryInput(REVENUE_BY_KIND[kind], credit=amount),
            ),
            on=on,
            memo=f"{kind.value} charge on invoice {invoice.number}: {clean}",
        )
    return AddedCharge(invoice=updated, kind=kind, description=clean, amount=amount, on=on)


def reverse_charge(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    amount: Money,
    *,
    reason: str,
    on: date,
    actor: str,
) -> Invoice:
    """Take a charge back off an invoice that has already gone out.

    A charge typed in a hurry with the wrong amount or against the wrong berth has to be
    correctable, and the correction has to leave a document behind: the office issues a credit
    note for the money and says why, so the invoice owes less and the revenue reverses the way
    any credit does. Nothing is deleted, because the bill the owner was sent said it.
    """
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    clean = reason.strip()
    if len(clean) < MIN_DESCRIPTION:
        raise ValidationError(
            "a reversal needs a reason somebody can read",
            given=clean,
            shortest=MIN_DESCRIPTION,
        )
    if amount.cents <= 0:
        raise ValidationError("a reversal has to be positive", given=str(amount))
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can have a charge reversed",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        if amount > invoice.total:
            raise ConflictError(
                "that is more than the invoice was ever billed for",
                invoice=invoice.number,
                total=str(invoice.total),
                given=str(amount),
            )
        CreditNoteRepository(connection, clock).issue(
            invoice_id=invoice.id,
            amount=amount,
            reason=f"charge reversed: {clean}",
            charge_reversal=True,
            issued_on=on,
            actor=actor,
        )
        return invoices.get(invoice.id)
