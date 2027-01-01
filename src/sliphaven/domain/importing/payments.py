"""Importing a bank statement.

The office exports the month's receipts from the bank and pastes them in. Each
row carries a date, an amount and whatever the payer wrote in the reference
field; the reference has to contain an invoice number, which is how a receipt
finds the invoice it settles.

A row that cannot be applied is reported with its line number and left alone: an
import that stopped at the first bad row would leave an operator reconciling by
hand anyway. The file runs in one transaction, so a refusal part way through
leaves nothing half-written.

Last week's file can be imported again: a row that is on file already is counted, not
posted a second time.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import parse_day, read_rows
from sliphaven.domain.importing.on_file import OnFile
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import NotFoundError, SliphavenError, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository

COLUMNS = ("date", "amount", "reference")
DEFAULT_METHOD = "transfer"


def import_payments(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Record one payment per row, matching the invoice named in the reference."""
    open_invoices = {
        invoice.number.casefold(): invoice
        for invoice in InvoiceRepository(connection, clock).list_all(status=InvoiceStatus.ISSUED)
    }
    payments = PaymentRepository(connection, clock)
    return run_import(
        connection,
        kind="payment",
        dry_run=dry_run,
        work=lambda: _apply_rows(payments, path, actor, open_invoices),
    )


def _apply_rows(
    payments: PaymentRepository,
    path: Path,
    actor: str,
    open_invoices: dict[str, Invoice],
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    seen = OnFile(payments)
    skipped = 0
    for row in read_rows(path, COLUMNS):
        try:
            invoice = match_invoice(row.values["reference"], open_invoices)
            amount = Money.parse(row.values["amount"])
            method = row.values.get("method", "").strip() or DEFAULT_METHOD
            received_on = parse_day(row.values["date"])
            reference = row.values["reference"].strip() or None
            if seen.holds(invoice.id, amount, method, received_on, reference):
                skipped += 1
                continue
            payment = payments.record(
                invoice_id=invoice.id,
                amount=amount,
                method=method,
                received_on=received_on,
                reference=reference,
                actor=actor,
            )
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=error.message, code=error.code))
            continue
        created.append(payment.id)
    return created, failures, skipped


def match_invoice(reference: str, open_invoices: dict[str, Invoice]) -> Invoice:
    """Find the open invoice whose number appears in the bank's reference."""
    text = reference.strip().casefold()
    if not text:
        raise ValidationError("the row has no reference to match an invoice on")
    for number, invoice in open_invoices.items():
        if number and number in text:
            return invoice
    raise NotFoundError("no open invoice matches that reference", reference=reference)
