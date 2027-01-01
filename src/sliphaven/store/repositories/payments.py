"""Payments settle an issued invoice and post to the ledger in the same write."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import Payment
from sliphaven.spec.enums import Account, InvoiceStatus
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    require_bill_issued,
    text,
)
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

_COLUMNS = (
    "id, invoice_id, amount_cents, method, received_on, reference, created_at,"
    " reversed_on, reverse_reason"
)


def _to_payment(row: sqlite3.Row) -> Payment:
    return Payment(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        amount=Money(integer(row, "amount_cents")),
        method=text(row, "method"),
        received_on=date.fromisoformat(text(row, "received_on")),
        reference=opt_text(row, "reference"),
        created_at=text(row, "created_at"),
        reversed_on=_opt_day(row, "reversed_on"),
        reverse_reason=opt_text(row, "reverse_reason") or "",
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    """A stored day, or nothing when the column has never been written."""
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


class PaymentRepository(Audited):
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        super().__init__(connection, clock)
        self._invoices = InvoiceRepository(connection, clock)
        self._ledger = LedgerRepository(connection, clock)

    def _received_before_credit(self, invoice_id: str, on: date, excess: int) -> bool:
        """Cash already received can become refundable through a subsequent rebill."""
        row = self._connection.execute(
            "SELECT coalesce(sum(credited-amount_cents),0) FROM money_movements "
            "WHERE invoice_id=? AND day>? AND kind IN ('power','water') "
            "AND (event='meter' OR (event='credit' AND id IN "
            "(SELECT id FROM credit_notes WHERE revenue_kind IS NOT NULL)))",
            (invoice_id, on.isoformat()),
        ).fetchone()
        return excess <= int(row[0])

    def on_file(
        self,
        invoice_id: str,
        *,
        amount: Money,
        method: str,
        received_on: date,
        reference: str | None,
    ) -> int:
        """How many standing payments already say exactly this. A reversed one doesn't count."""
        row = self._connection.execute(
            "SELECT count(*) AS found FROM payments WHERE invoice_id=? AND amount_cents=?"
            " AND method=? AND received_on=? AND coalesce(reference,'')=? AND reversed_on IS NULL",
            (
                invoice_id,
                amount.cents,
                method.strip(),
                received_on.isoformat(),
                (reference or "").strip(),
            ),
        ).fetchone()
        return integer(row, "found")

    def record(
        self,
        *,
        invoice_id: str,
        amount: Money,
        method: str,
        received_on: date,
        reference: str | None,
        actor: str,
    ) -> Payment:
        actor = require_actor(actor)
        clean_method = method.strip()
        if not clean_method:
            raise ValidationError("a payment needs a method")
        if amount.cents <= 0:
            raise ValidationError("a payment must be positive", given=str(amount))
        invoice = self._invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can take a payment",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        require_bill_issued(invoice, received_on)
        if amount > invoice.outstanding and not self._received_before_credit(
            invoice_id, received_on, amount.cents - invoice.outstanding.cents
        ):
            raise ConflictError(
                "a payment cannot exceed what the invoice still owes",
                invoice=invoice.number,
                outstanding_cents=invoice.outstanding.cents,
                given_cents=amount.cents,
            )
        payment = Payment(
            id=new_id("pay", now=self._clock.now()),
            invoice_id=invoice_id,
            amount=amount,
            method=clean_method,
            received_on=received_on,
            reference=(reference or "").strip() or None,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO payments (id, invoice_id, amount_cents, method, received_on,"
            " reference, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                payment.id,
                payment.invoice_id,
                payment.amount.cents,
                payment.method,
                payment.received_on.isoformat(),
                payment.reference,
                payment.created_at,
            ),
        )
        self._invoices.apply_payment(invoice_id, amount)
        self._ledger.post(
            [
                LedgerEntryInput(Account.CASH, debit=amount),
                LedgerEntryInput(Account.RECEIVABLE, credit=amount),
            ],
            on=received_on,
            memo=f"Payment for invoice {invoice.number}",
        )
        self.audit(
            "payment.record",
            "payment",
            payment.id,
            {"invoice": invoice.number, "amount_cents": amount.cents, "method": clean_method},
            actor=actor,
        )
        return payment

    def reverse(self, payment_id: str, *, on: date, reason: str, actor: str) -> Payment:
        """Take a payment back: the invoice owes it again and the cash book loses it.

        The row stays where it is, with the day and the reason beside it, because a payment that
        vanishes takes the explanation of the correction with it.
        """
        actor = require_actor(actor)
        payment = self.get(payment_id)
        if payment.reversed:
            raise ConflictError("that payment has already been reversed", payment=payment.id)
        invoice = self._invoices.get(payment.invoice_id)
        self._connection.execute(
            "UPDATE payments SET reversed_on = ?, reverse_reason = ? WHERE id = ?",
            (on.isoformat(), reason, payment.id),
        )
        self._invoices.release_payment(invoice.id, payment.amount)
        self._ledger.post(
            [
                LedgerEntryInput(Account.RECEIVABLE, debit=payment.amount),
                LedgerEntryInput(Account.CASH, credit=payment.amount),
            ],
            on=on,
            memo=f"Payment reversed on invoice {invoice.number}: {reason}",
        )
        self.audit(
            "payment.reverse",
            "payment",
            payment.id,
            {
                "invoice": invoice.number,
                "amount_cents": payment.amount.cents,
                "reason": reason,
                "reversed_on": on.isoformat(),
            },
            actor=actor,
        )
        return self.get(payment.id)

    def with_reference(self, reference: str) -> list[Payment]:
        """Every payment carrying one bank reference, oldest first."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM payments WHERE reference = ? ORDER BY received_on, id",
            (reference,),
        )
        return [_to_payment(row) for row in rows]

    def reversed_between(self, start: date, end: date) -> list[Payment]:
        """Every payment taken back in a closed range of days, oldest reversal first."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM payments WHERE reversed_on BETWEEN ? AND ?"
            " ORDER BY reversed_on, id",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_payment(row) for row in rows]

    def get(self, payment_id: str) -> Payment:
        row = self._row(f"SELECT {_COLUMNS} FROM payments WHERE id = ?", (payment_id,))
        if row is None:
            raise NotFoundError("no payment with that id", payment_id=payment_id)
        return _to_payment(row)

    def for_invoices(self, invoice_ids: list[str]) -> list[Payment]:
        """Every payment on any of these invoices, oldest first."""
        if not invoice_ids:
            return []
        marks = ", ".join("?" for _ in invoice_ids)
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM payments WHERE invoice_id IN ({marks})"
            " ORDER BY received_on, id",
            tuple(invoice_ids),
        )
        return [_to_payment(row) for row in rows]

    def list_between(self, start: date, end: date, *, method: str | None = None) -> list[Payment]:
        """Every payment received in a closed range of days, oldest first.

        The range includes both ends, because a desk reconciling a drawer asks for one
        day and means all of it.
        """
        if end < start:
            raise ValidationError(
                "a range has to end on or after it starts",
                given=f"{start.isoformat()}..{end.isoformat()}",
            )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM payments WHERE received_on BETWEEN ? AND ?"
            " AND (? IS NULL OR method = ?) ORDER BY received_on, id",
            (start.isoformat(), end.isoformat(), method, method),
        )
        return [_to_payment(row) for row in rows]

    def list_for_invoice(self, invoice_id: str) -> list[Payment]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM payments WHERE invoice_id = ? ORDER BY received_on, id",
            (invoice_id,),
        )
        return [_to_payment(row) for row in rows]
