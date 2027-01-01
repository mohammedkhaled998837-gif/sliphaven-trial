"""A bank statement read as payments against the marina's own invoices.

The office gets a transfer list from the bank and types the same twelve payments into the tool. This
reads the list instead: every row is matched to an invoice before anything is written, so a
statement with one line the marina cannot place is refused whole rather than half-posted. A line
that is on file already is left out and counted, so the same statement can be read again.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from sliphaven.clock import Clock
from sliphaven.domain.importing.on_file import OnFile
from sliphaven.errors import NotFoundError, ValidationError
from sliphaven.money import Money
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.common import require_actor
from sliphaven.store.repositories.payments import PaymentRepository

COLUMNS = ("invoice", "amount", "method", "received_on", "reference")


@dataclass(frozen=True, slots=True)
class PaymentRow:
    """One line of the statement, with the line it came from so a refusal can name it."""

    line: int
    invoice: str
    amount: Money
    method: str
    received_on: date
    reference: str


@dataclass(frozen=True, slots=True)
class BulkPaymentResult:
    posted: tuple[PaymentRow, ...]
    total: Money
    dry_run: bool
    skipped: tuple[PaymentRow, ...] = ()

    @property
    def count(self) -> int:
        return len(self.posted)


def _row_from(line: int, raw: dict[str, str]) -> PaymentRow:
    """Read one line of the statement, naming the line in anything it refuses."""
    invoice = (raw.get("invoice") or "").strip()
    method = (raw.get("method") or "").strip()
    if not invoice:
        raise ValidationError("a payment needs the invoice it settles", line=line)
    if not method:
        raise ValidationError("a payment needs a method", line=line, invoice=invoice)
    try:
        amount = Money.parse((raw.get("amount") or "").strip())
    except ValidationError as wrong:
        raise ValidationError(
            "that is not an amount", line=line, amount=raw.get("amount")
        ) from wrong
    if amount.cents <= 0:
        raise ValidationError("a payment must be positive", line=line, amount=str(amount))
    try:
        received_on = datetime.strptime((raw.get("received_on") or "").strip(), "%Y-%m-%d").date()
    except ValueError as wrong:
        raise ValidationError(
            "that is not a day", line=line, received_on=raw.get("received_on")
        ) from wrong
    return PaymentRow(
        line=line,
        invoice=invoice,
        amount=amount,
        method=method,
        received_on=received_on,
        reference=(raw.get("reference") or "").strip(),
    )


def parse_payment_sheet(text: str) -> list[PaymentRow]:
    """Read the statement, refusing the whole file when any row cannot be used."""
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationError("the payment sheet is empty")
    missing = [name for name in COLUMNS if name not in reader.fieldnames]
    if missing:
        raise ValidationError(
            f"the payment sheet is missing a column: {', '.join(missing)}", missing=missing
        )
    rows = [_row_from(line, raw) for line, raw in enumerate(reader, start=2)]
    if not rows:
        raise ValidationError("the payment sheet has no payments in it")
    return rows


def post_payments(
    connection: sqlite3.Connection,
    clock: Clock,
    rows: list[PaymentRow],
    *,
    actor: str,
    dry_run: bool = False,
) -> BulkPaymentResult:
    """Post every payment, or none of them.

    Every invoice is resolved before the first payment is written, and the whole sheet is one
    transaction: a statement that names a bill the marina does not have leaves nothing behind.
    """
    from sliphaven.store.repositories import resolve

    require_actor(actor)
    resolved: list[tuple[PaymentRow, str]] = []
    for row in rows:
        try:
            found = resolve.invoice(connection, clock, row.invoice)
        except NotFoundError as missing:
            raise ValidationError(
                "no invoice with that number", line=row.line, invoice=row.invoice
            ) from missing
        resolved.append((row, found.id))
    payments = PaymentRepository(connection, clock)
    with transaction(connection):
        connection.execute("SAVEPOINT payment_sheet")
        on_file = OnFile(payments)
        posted: list[PaymentRow] = []
        skipped: list[PaymentRow] = []
        for row, invoice_id in resolved:
            if on_file.holds(
                invoice_id, row.amount, row.method, row.received_on, row.reference or None
            ):
                skipped.append(row)
                continue
            posted.append(row)
            payments.record(
                invoice_id=invoice_id,
                amount=row.amount,
                method=row.method,
                received_on=row.received_on,
                reference=row.reference or None,
                actor=actor,
            )
        if dry_run:
            connection.execute("ROLLBACK TO SAVEPOINT payment_sheet")
        connection.execute("RELEASE SAVEPOINT payment_sheet")
    return BulkPaymentResult(
        posted=tuple(posted),
        total=Money.sum(row.amount for row in posted),
        dry_run=dry_run,
        skipped=tuple(skipped),
    )
