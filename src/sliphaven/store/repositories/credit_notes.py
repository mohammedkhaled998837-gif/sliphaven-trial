"""Credit notes: the correction path once an invoice has taken money.

A void is only allowed before a payment lands. After that the original document
stays as issued and a credit note reduces what it owes, which is what an
accountant expects to find in the file.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.posting import reversal_entries
from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import CreditNote
from sliphaven.spec.enums import ChargeKind, InvoiceStatus
from sliphaven.store.repositories.common import (
    Audited,
    insert_row,
    integer,
    require_actor,
    require_bill_issued,
    text,
)
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository

_COLUMNS = "id, invoice_id, number, amount_cents, reason, issued_on, created_at"


def _to_note(row: sqlite3.Row) -> CreditNote:
    return CreditNote(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        number=text(row, "number"),
        amount=Money(integer(row, "amount_cents")),
        reason=text(row, "reason"),
        issued_on=date.fromisoformat(text(row, "issued_on")),
        created_at=text(row, "created_at"),
    )


class CreditNoteRepository(Audited):
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        super().__init__(connection, clock)
        self._invoices = InvoiceRepository(connection, clock)
        self._ledger = LedgerRepository(connection, clock)

    def issue(
        self,
        *,
        invoice_id: str,
        amount: Money,
        reason: str,
        issued_on: date,
        actor: str,
        unused_berth_days: bool = False,
        revenue_kind: ChargeKind | None = None,
        quantity_milli: int = 0,
        charge_reversal: bool = False,
    ) -> CreditNote:
        actor = require_actor(actor)
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("a credit note needs a reason")
        if amount.cents <= 0:
            raise ValidationError("a credit note must be positive", given=str(amount))
        invoice = self._invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can be credited",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        require_bill_issued(invoice, issued_on)
        lines = self._invoices.lines_for(invoice_id)
        if unused_berth_days:
            revenue_kind = ChargeKind.BERTH
        if revenue_kind is not None:
            lines = [line for line in lines if line.kind is revenue_kind]
        limit = invoice.outstanding
        if revenue_kind in (ChargeKind.POWER, ChargeKind.WATER) or unused_berth_days:
            limit = min(limit + invoice.paid, Money.sum(line.amount for line in lines))
        if amount > limit:
            raise ConflictError(
                "a credit cannot exceed what the invoice still owes",
                invoice=invoice.number,
                outstanding_cents=invoice.outstanding.cents,
                given_cents=amount.cents,
            )
        note = CreditNote(
            id=new_id("crn", now=self._clock.now()),
            invoice_id=invoice_id,
            number=self._next_number(issued_on.year),
            amount=amount,
            reason=clean_reason,
            issued_on=issued_on,
            created_at=self._clock.now().isoformat(),
        )
        insert_row(
            self._connection,
            "credit_notes",
            {
                "id": note.id,
                "invoice_id": note.invoice_id,
                "number": note.number,
                "revenue_kind": revenue_kind.value if revenue_kind else None,
                "quantity_milli": quantity_milli,
                "charge_reversal": int(charge_reversal),
                "amount_cents": note.amount.cents,
                "reason": note.reason,
                "issued_on": note.issued_on.isoformat(),
                "created_at": note.created_at,
            },
        )
        self._invoices.apply_credit(invoice_id, amount)
        self._ledger.post(
            reversal_entries(lines, amount),
            on=issued_on,
            memo=f"Credit note {note.number} against invoice {invoice.number}",
        )
        self.audit(
            "credit_note.issue",
            "credit_note",
            note.id,
            {"invoice": invoice.number, "amount_cents": amount.cents, "reason": clean_reason},
            actor=actor,
        )
        return note

    def _next_number(self, year: int) -> str:
        prefix = f"CRN-{year}-"
        row = self._row(
            "SELECT number FROM credit_notes WHERE number LIKE ? ORDER BY number DESC LIMIT 1",
            (f"{prefix}%",),
        )
        if row is None:
            return f"{prefix}0001"
        return f"{prefix}{int(text(row, 'number').rsplit('-', 1)[-1]) + 1:04d}"

    def get(self, note_id: str) -> CreditNote:
        row = self._row(f"SELECT {_COLUMNS} FROM credit_notes WHERE id = ?", (note_id,))
        if row is None:
            raise NotFoundError("no credit note with that id", credit_note_id=note_id)
        return _to_note(row)

    def for_invoices(self, invoice_ids: list[str]) -> list[CreditNote]:
        """Every credit note on any of these invoices, oldest first."""
        if not invoice_ids:
            return []
        marks = ", ".join("?" for _ in invoice_ids)
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM credit_notes WHERE invoice_id IN ({marks})"
            " ORDER BY issued_on, id",
            tuple(invoice_ids),
        )
        return [_to_note(row) for row in rows]

    def list_for_invoice(self, invoice_id: str) -> list[CreditNote]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM credit_notes WHERE invoice_id = ? ORDER BY issued_on, id",
            (invoice_id,),
        )
        return [_to_note(row) for row in rows]
