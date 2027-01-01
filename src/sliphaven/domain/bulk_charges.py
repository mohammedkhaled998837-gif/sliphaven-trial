"""Charges typed once and applied to a month of invoices.

The office types the same charge onto a dozen bills after a storm: a cleat, a fender, a night in the
wrong berth. Doing that one command at a time is where the mistakes come from, so the sheet is read
and checked in full first, and nothing is applied unless every row makes sense.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.charges import add_charge
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.common import require_actor

COLUMNS = ("invoice", "kind", "description", "amount")


@dataclass(frozen=True, slots=True)
class ChargeRow:
    """One line of the sheet, with the line it came from so a refusal can name it."""

    line: int
    invoice: str
    kind: ChargeKind
    description: str
    amount: Money


@dataclass(frozen=True, slots=True)
class BulkChargeResult:
    applied: tuple[ChargeRow, ...]
    total: Money
    dry_run: bool

    @property
    def count(self) -> int:
        return len(self.applied)


def parse_charge_sheet(text: str) -> list[ChargeRow]:
    """Read the sheet, refusing the whole file when any row is wrong.

    A half-applied sheet is worse than a refused one: the office cannot tell which rows landed, and
    the invoices it did not reach are the ones nobody looks at again.
    """
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationError("the charge sheet is empty")
    missing = [name for name in COLUMNS if name not in reader.fieldnames]
    if missing:
        raise ValidationError(
            f"the charge sheet is missing a column: {', '.join(missing)}", missing=missing
        )
    rows: list[ChargeRow] = []
    for line, raw in enumerate(reader, start=2):
        invoice = (raw.get("invoice") or "").strip()
        kind = (raw.get("kind") or "").strip()
        description = (raw.get("description") or "").strip()
        amount = (raw.get("amount") or "").strip()
        if not invoice:
            raise ValidationError("a charge needs the invoice it belongs on", line=line)
        if not description:
            raise ValidationError("a charge needs a description", line=line, invoice=invoice)
        try:
            parsed_kind = ChargeKind.parse(kind)
        except ValueError as wrong:
            raise ValidationError("that is not a kind of charge", line=line, kind=kind) from wrong
        try:
            parsed_amount = Money.parse(amount)
        except ValidationError as wrong:
            raise ValidationError("that is not an amount", line=line, amount=amount) from wrong
        if parsed_amount.cents <= 0:
            raise ValidationError("a charge must be positive", line=line, amount=amount)
        rows.append(
            ChargeRow(
                line=line,
                invoice=invoice,
                kind=parsed_kind,
                description=description,
                amount=parsed_amount,
            )
        )
    if not rows:
        raise ValidationError("the charge sheet has no charges in it")
    return rows


def apply_charges(
    connection: sqlite3.Connection,
    clock: Clock,
    rows: list[ChargeRow],
    *,
    actor: str,
    on: date,
    dry_run: bool = False,
) -> BulkChargeResult:
    """Apply every row to its invoice, or none of them.

    The invoices are resolved before anything is written, so a sheet that names one bill the marina
    does not have is refused whole rather than half-applied.
    """
    from sliphaven.errors import NotFoundError
    from sliphaven.store.repositories import resolve

    require_actor(actor)
    resolved: list[tuple[ChargeRow, str]] = []
    for row in rows:
        try:
            found = resolve.invoice(connection, clock, row.invoice)
        except NotFoundError as missing:
            raise ValidationError(
                "no invoice with that number", line=row.line, invoice=row.invoice
            ) from missing
        resolved.append((row, found.id))
    if dry_run:
        return BulkChargeResult(
            applied=tuple(row for row, _invoice_id in resolved),
            total=Money.sum(row.amount for row in rows),
            dry_run=True,
        )
    with transaction(connection):
        for row, invoice_id in resolved:
            add_charge(
                connection,
                clock,
                invoice_id,
                kind=row.kind,
                description=row.description,
                amount=row.amount,
                on=on,
                actor=actor,
            )
    return BulkChargeResult(
        applied=tuple(row for row, _invoice_id in resolved),
        total=Money.sum(row.amount for row in rows),
        dry_run=False,
    )
