"""The late fees charged onto overdue invoices, one row per fee."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import LateFeeRecord
from sliphaven.store.repositories.common import Audited, integer, opt_text, text


def _to_record(row: sqlite3.Row) -> LateFeeRecord:
    return LateFeeRecord(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        charged_on=date.fromisoformat(text(row, "charged_on")),
        days_late=integer(row, "days_late"),
        rate_bps=integer(row, "rate_bps"),
        amount=Money(integer(row, "amount_cents")),
        waived=Money(integer(row, "waived_cents")),
        waived_on=None
        if opt_text(row, "waived_on") is None
        else date.fromisoformat(opt_text(row, "waived_on") or ""),
        waive_reason=opt_text(row, "waive_reason") or "",
    )


class LateFeeRepository(Audited):
    def record(
        self,
        *,
        invoice_id: str,
        charged_on: date,
        days_late: int,
        rate_bps: int,
        amount: Money,
        actor: str,
    ) -> LateFeeRecord:
        """Write one fee, after the caller has checked it is not a repeat."""
        record_id = new_id("laf", now=self._clock.now())
        self._connection.execute(
            "INSERT INTO invoice_late_fees (id, invoice_id, charged_on, days_late, rate_bps,"
            " amount_cents, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                record_id,
                invoice_id,
                charged_on.isoformat(),
                days_late,
                rate_bps,
                amount.cents,
                self._clock.now().isoformat(),
            ),
        )
        self.audit(
            "invoice.late_fee",
            "invoice",
            invoice_id,
            {"days_late": days_late, "rate_bps": rate_bps, "amount_cents": amount.cents},
            actor=actor,
        )
        return self.get(record_id)

    def get(self, record_id: str) -> LateFeeRecord:
        row = self._connection.execute(
            "SELECT * FROM invoice_late_fees WHERE id = ?", (record_id,)
        ).fetchone()
        if row is None:
            raise KeyError(record_id)
        return _to_record(row)

    def for_invoice(self, invoice_id: str) -> tuple[LateFeeRecord, ...]:
        rows = self._connection.execute(
            "SELECT * FROM invoice_late_fees WHERE invoice_id = ? ORDER BY charged_on, id",
            (invoice_id,),
        ).fetchall()
        return tuple(_to_record(row) for row in rows)

    def for_invoices(self, invoice_ids: list[str]) -> tuple[LateFeeRecord, ...]:
        """Every fee charged on any of these invoices, oldest first."""
        if not invoice_ids:
            return ()
        marks = ", ".join("?" for _ in invoice_ids)
        rows = self._connection.execute(
            f"SELECT * FROM invoice_late_fees WHERE invoice_id IN ({marks})"
            " ORDER BY charged_on, id",
            tuple(invoice_ids),
        ).fetchall()
        return tuple(_to_record(row) for row in rows)

    def waive(self, record_id: str, amount: Money, *, on: date, reason: str) -> None:
        """Mark part of a charged fee waived, so the next sweep does not charge it again."""
        self._connection.execute(
            "UPDATE invoice_late_fees SET waived_cents = waived_cents + ?, waived_on = ?,"
            " waive_reason = ? WHERE id = ?",
            (amount.cents, on.isoformat(), reason, record_id),
        )

    def total_for_invoice(self, invoice_id: str) -> Money:
        """Every fee still standing on one invoice, which is what the next charge deducts."""
        row = self._connection.execute(
            "SELECT coalesce(sum(amount_cents - waived_cents), 0) AS charged"
            " FROM invoice_late_fees WHERE invoice_id = ?",
            (invoice_id,),
        ).fetchone()
        return Money(integer(row, "charged"))

    def totals(self, *, as_of: date | None = None) -> dict[str, Money]:
        """What has been charged per invoice, for a report quoting the next charge.

        ``as_of`` limits the answer to the fees charged by that day, so a report for
        a past date does not deduct a fee that had not been charged yet.
        """
        sql = "SELECT invoice_id, sum(amount_cents) AS charged FROM invoice_late_fees"
        params: tuple[object, ...] = ()
        if as_of is not None:
            sql += " WHERE charged_on <= ?"
            params = (as_of.isoformat(),)
        rows = self._connection.execute(sql + " GROUP BY invoice_id", params).fetchall()
        return {text(row, "invoice_id"): Money(integer(row, "charged")) for row in rows}

    def charged_on(self, invoice_id: str, on: date) -> bool:
        row = self._connection.execute(
            "SELECT 1 FROM invoice_late_fees WHERE invoice_id = ? AND charged_on = ?",
            (invoice_id, on.isoformat()),
        ).fetchone()
        return row is not None
