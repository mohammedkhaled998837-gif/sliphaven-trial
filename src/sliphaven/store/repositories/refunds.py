"""Refunds: money the marina handed back, and why."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import Refund
from sliphaven.spec.enums import Account, InvoiceStatus
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    require_actor,
    require_bill_issued,
    text,
)
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

_COLUMNS = "id, invoice_id, amount_cents, method, reason, refunded_on, created_at"


def _to_refund(row: sqlite3.Row) -> Refund:
    return Refund(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        amount=Money(integer(row, "amount_cents")),
        method=text(row, "method"),
        reason=text(row, "reason"),
        refunded_on=date.fromisoformat(text(row, "refunded_on")),
        created_at=text(row, "created_at"),
    )


class RefundRepository(Audited):
    def __init__(self, connection: sqlite3.Connection, clock: Clock) -> None:
        super().__init__(connection, clock)
        self._invoices = InvoiceRepository(connection, clock)
        self._ledger = LedgerRepository(connection, clock)

    def record(
        self,
        *,
        invoice_id: str,
        amount: Money,
        method: str,
        reason: str,
        refunded_on: date,
        actor: str,
    ) -> Refund:
        """Hand money back against an invoice, and say why on the record."""
        actor = require_actor(actor)
        clean_method = method.strip()
        clean_reason = reason.strip()
        if not clean_method:
            raise ValidationError("a refund needs a method")
        if not clean_reason:
            raise ValidationError("a refund needs a reason")
        if amount.cents <= 0:
            raise ValidationError("a refund must be positive", given=str(amount))
        invoice = self._invoices.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can be refunded",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        require_bill_issued(invoice, refunded_on)
        if amount > invoice.paid:
            raise ConflictError(
                "a refund cannot exceed what the invoice has taken",
                invoice=invoice.number,
                paid_cents=invoice.paid.cents,
                given_cents=amount.cents,
            )
        refund = Refund(
            id=new_id("ref", now=self._clock.now()),
            invoice_id=invoice_id,
            amount=amount,
            method=clean_method,
            reason=clean_reason,
            refunded_on=refunded_on,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            f"INSERT INTO refunds ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                refund.id,
                refund.invoice_id,
                refund.amount.cents,
                refund.method,
                refund.reason,
                refund.refunded_on.isoformat(),
                refund.created_at,
            ),
        )
        # The bill was for the same work; what changed is that the marina no longer
        # holds the money, so the invoice has taken less and owes more again.
        self._invoices.apply_payment(invoice_id, Money(-amount.cents))
        self._ledger.post(
            (
                LedgerEntryInput(Account.RECEIVABLE, debit=amount),
                LedgerEntryInput(Account.CASH, credit=amount),
            ),
            on=refunded_on,
            memo=f"Refund on invoice {invoice.number}: {clean_reason}",
        )
        self.audit(
            "invoice.refund",
            "invoice",
            invoice_id,
            {
                "number": invoice.number,
                "amount_cents": amount.cents,
                "method": clean_method,
                "reason": clean_reason,
            },
            actor=actor,
        )
        return refund

    def for_invoice(self, invoice_id: str) -> tuple[Refund, ...]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM refunds WHERE invoice_id = ? ORDER BY refunded_on, id",
            (invoice_id,),
        )
        return tuple(_to_refund(row) for row in rows)

    def total_for_invoice(self, invoice_id: str) -> Money:
        row = self._row(
            "SELECT coalesce(sum(amount_cents), 0) AS total FROM refunds WHERE invoice_id = ?",
            (invoice_id,),
        )
        return Money(0 if row is None else integer(row, "total"))

    def for_invoices(self, invoice_ids: list[str]) -> tuple[Refund, ...]:
        """Every refund on any of these invoices, oldest first."""
        if not invoice_ids:
            return ()
        marks = ", ".join("?" for _ in invoice_ids)
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM refunds WHERE invoice_id IN ({marks})"
            " ORDER BY refunded_on, id",
            tuple(invoice_ids),
        )
        return tuple(_to_refund(row) for row in rows)

    def between(self, start: date, end: date) -> tuple[Refund, ...]:
        """Every refund handed back in a closed range of days, oldest first."""
        if end < start:
            raise ValidationError(
                "a range has to end on or after it starts",
                given=f"{start.isoformat()}..{end.isoformat()}",
            )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM refunds WHERE refunded_on BETWEEN ? AND ?"
            " ORDER BY refunded_on, id",
            (start.isoformat(), end.isoformat()),
        )
        return tuple(_to_refund(row) for row in rows)

    def totals(self, *, as_of: date | None = None) -> dict[str, Money]:
        """What was refunded per invoice, for a report that has to net it off."""
        sql = "SELECT invoice_id, sum(amount_cents) AS total FROM refunds"
        params: tuple[object, ...] = ()
        if as_of is not None:
            sql += " WHERE refunded_on <= ?"
            params = (as_of.isoformat(),)
        rows = self._connection.execute(sql + " GROUP BY invoice_id", params).fetchall()
        return {text(row, "invoice_id"): Money(integer(row, "total")) for row in rows}
