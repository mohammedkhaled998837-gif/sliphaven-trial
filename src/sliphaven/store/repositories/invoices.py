"""Invoices and their lines.

An invoice is one document for one subject over one period, which is what makes
a billing run idempotent: the unique key on (subject kind, subject, period
start) means a second run for the same month finds the first invoice instead of
writing a duplicate.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Invoice, InvoiceLine
from sliphaven.spec.enums import Account, ChargeKind, InvoiceStatus
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    bound_list,
    insert_row,
    integer,
    opt_text,
    require_actor,
    require_bill_issued,
    text,
    update_row,
)
from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

_INVOICE_COLUMNS = (
    "id, number, subject_kind, subject_id, period_start, period_end, status, issued_on, "
    "total_cents, paid_cents, credited_cents, written_off_cents, created_at, "
    "disputed_on, dispute_reason, dispute_lifted_on, dispute_resolution"
)
_LINE_COLUMNS = (
    "id, invoice_id, ordinal, kind, description, quantity_milli, unit_amount_cents, amount_cents"
)


def _to_invoice(row: sqlite3.Row) -> Invoice:
    return Invoice(
        id=text(row, "id"),
        number=text(row, "number"),
        subject_kind=text(row, "subject_kind"),
        subject_id=text(row, "subject_id"),
        period=DateRange(
            date.fromisoformat(text(row, "period_start")),
            date.fromisoformat(text(row, "period_end")),
        ),
        status=InvoiceStatus.parse(text(row, "status")),
        issued_on=_optional_date(opt_text(row, "issued_on")),
        total=Money(integer(row, "total_cents")),
        paid=Money(integer(row, "paid_cents")),
        credited=Money(integer(row, "credited_cents")),
        written_off=Money(integer(row, "written_off_cents")),
        created_at=text(row, "created_at"),
        disputed_on=_optional_date(opt_text(row, "disputed_on")),
        dispute_reason=opt_text(row, "dispute_reason") or "",
        dispute_lifted_on=_optional_date(opt_text(row, "dispute_lifted_on")),
        dispute_resolution=opt_text(row, "dispute_resolution") or "",
    )


def _to_line(row: sqlite3.Row) -> InvoiceLine:
    return InvoiceLine(
        id=text(row, "id"),
        invoice_id=text(row, "invoice_id"),
        ordinal=integer(row, "ordinal"),
        kind=ChargeKind.parse(text(row, "kind")),
        description=text(row, "description"),
        quantity_milli=integer(row, "quantity_milli"),
        unit_amount=Money(integer(row, "unit_amount_cents")),
        amount=Money(integer(row, "amount_cents")),
    )


def _optional_date(value: str | None) -> date | None:
    return None if not value else date.fromisoformat(value)


class InvoiceRepository(Audited):
    def create(
        self,
        *,
        subject_kind: str,
        subject_id: str,
        period: DateRange,
        lines: list[ChargeLine],
        issue: bool,
        actor: str,
    ) -> Invoice:
        actor = require_actor(actor)
        if subject_kind not in ("contract", "stay"):
            raise ValidationError("an invoice bills a contract or a stay", given=subject_kind)
        if not lines:
            raise ValidationError("an invoice needs at least one line")
        if period.days < 1:
            raise ValidationError(
                "an invoice needs a period of at least one day", given=str(period)
            )
        existing = self.find(subject_kind, subject_id, period.start)
        if existing is not None:
            raise ConflictError(
                "that subject is already invoiced for this period", invoice=existing.number
            )
        today = self._clock.today()
        invoice_id = new_id("inv", now=self._clock.now())
        total = Money.sum(line.amount for line in lines)
        if total.is_negative:
            raise ValidationError("an invoice total cannot be negative", given=str(total))
        insert_row(
            self._connection,
            "invoices",
            {
                "id": invoice_id,
                "number": self._next_number(today.year),
                "subject_kind": subject_kind,
                "subject_id": subject_id,
                "period_start": period.start.isoformat(),
                "period_end": period.end.isoformat(),
                "status": (InvoiceStatus.ISSUED if issue else InvoiceStatus.DRAFT).value,
                "issued_on": today.isoformat() if issue else None,
                "total_cents": total.cents,
                "paid_cents": 0,
                "credited_cents": 0,
                "created_at": self._clock.now().isoformat(),
            },
        )
        for ordinal, line in enumerate(lines, start=1):
            insert_row(
                self._connection,
                "invoice_lines",
                {
                    "id": new_id("lin", now=self._clock.now()),
                    "invoice_id": invoice_id,
                    "ordinal": ordinal,
                    "source": "bill",
                    "kind": line.kind.value,
                    "description": line.description.strip(),
                    "quantity_milli": line.quantity_milli,
                    "unit_amount_cents": line.unit_amount.cents,
                    "amount_cents": line.amount.cents,
                },
            )
        self.audit(
            "invoice.create",
            "invoice",
            invoice_id,
            {
                "subject_kind": subject_kind,
                "subject_id": subject_id,
                "period": str(period),
                "total_cents": total.cents,
                "lines": len(lines),
                "issued": issue,
            },
            actor=actor,
        )
        return self.get(invoice_id)

    def add_charge_line(
        self,
        invoice_id: str,
        *,
        kind: ChargeKind,
        description: str,
        amount: Money,
        actor: str,
        on: date,
        metered: int | None = None,
    ) -> Invoice:
        """Add one charge to an issued invoice, and raise its total by that much."""
        actor = require_actor(actor)
        invoice = self.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can take another charge",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        if amount.cents <= 0:
            raise ValidationError("a charge has to be positive", given=str(amount))
        clean = description.strip()
        if not clean:
            raise ValidationError("a charge needs a description")
        next_ordinal = self._connection.execute(
            "SELECT coalesce(max(ordinal), 0) + 1 FROM invoice_lines WHERE invoice_id = ?",
            (invoice_id,),
        ).fetchone()[0]
        insert_row(
            self._connection,
            "invoice_lines",
            {
                "id": new_id("lin", now=self._clock.now()),
                "invoice_id": invoice_id,
                "ordinal": int(next_ordinal),
                "kind": kind.value,
                "description": clean,
                "quantity_milli": 1000 if metered is None else metered,
                "posted_on": on.isoformat(),
                "source": "charge" if metered is None else "meter",
                "unit_amount_cents": amount.cents,
                "amount_cents": amount.cents,
            },
        )
        self._connection.execute(
            "UPDATE invoices SET total_cents = total_cents + ? WHERE id = ?",
            (amount.cents, invoice_id),
        )
        self.audit(
            "invoice.charge",
            "invoice",
            invoice_id,
            {
                "kind": kind.value,
                "metered": metered is not None,
                "amount_cents": amount.cents,
                "description": clean,
                "on": on.isoformat(),
            },
            actor=actor,
        )
        return self.get(invoice_id)

    def _next_number(self, year: int) -> str:
        prefix = f"INV-{year}-"
        row = self._row(
            "SELECT number FROM invoices WHERE number LIKE ? ORDER BY number DESC LIMIT 1",
            (f"{prefix}%",),
        )
        if row is None:
            return f"{prefix}0001"
        tail = text(row, "number").rsplit("-", 1)[-1]
        return f"{prefix}{int(tail) + 1:04d}"

    def _invoices(self, where: str, params: Sequence[object] = ()) -> list[Invoice]:
        """Every invoice matching one WHERE clause, in number order."""
        rows = self._rows(f"SELECT {_INVOICE_COLUMNS} FROM invoices {where}", params)
        return [_to_invoice(row) for row in rows]

    def get(self, invoice_id: str) -> Invoice:
        row = self._row(f"SELECT {_INVOICE_COLUMNS} FROM invoices WHERE id = ?", (invoice_id,))
        if row is None:
            raise NotFoundError("no invoice with that id", invoice_id=invoice_id)
        return _to_invoice(row)

    def find(self, subject_kind: str, subject_id: str, period_start: date) -> Invoice | None:
        found = self._invoices(
            "WHERE subject_kind = ? AND subject_id = ? AND period_start = ? AND status <> 'void'",
            (subject_kind, subject_id, period_start.isoformat()),
        )
        return found[0] if found else None

    def list_for_dock(self, dock_id: str) -> list[Invoice]:
        """Every invoice raised on a berth of one dock, oldest first."""
        rows = self._rows(
            f"SELECT {_INVOICE_COLUMNS} FROM invoices i WHERE"
            " json_extract(i.terms,'$.berth') IN (SELECT id FROM berths WHERE dock_id=?)"
            " ORDER BY coalesce(i.issued_on, i.period_start), i.number",
            (dock_id,),
        )
        return [_to_invoice(row) for row in rows]

    def list_for_owner(self, owner_id: str) -> list[Invoice]:
        """An invoice keeps the customer it was issued to after a transfer."""
        rows = self._rows(
            f"SELECT {_INVOICE_COLUMNS} FROM invoices i WHERE "
            "json_extract(i.terms,'$.owner')=? "
            "ORDER BY coalesce(i.issued_on, i.period_start), i.number",
            (owner_id,),
        )
        return [_to_invoice(row) for row in rows]

    def register(self, period: DateRange, *, status: InvoiceStatus | None = None) -> list[Invoice]:
        """Documents billed inside a window as they stood at its close."""
        from dataclasses import replace
        from datetime import timedelta

        from sliphaven.store.money_days import movements

        if status is InvoiceStatus.DRAFT:
            return self.list_all(period=period, status=status)
        rows = movements(
            self._connection,
            """
            SELECT b.*,i.voided_on FROM balances b JOIN invoice_days i ON i.id=b.id
            WHERE i.billed_on>=? AND i.billed_on<? ORDER BY b.number
        """,
            through=period.end - timedelta(days=1),
            params=(period.start.isoformat(), period.end.isoformat()),
        )
        docs = {doc.id: doc for doc in self.list_by_ids([row["id"] for row in rows])}
        result = []
        for row in rows:
            void = row["voided_on"]
            state = (
                InvoiceStatus.VOID
                if void and void < period.end.isoformat()
                else InvoiceStatus.ISSUED
            )
            if status is None or state is status:
                result.append(
                    replace(
                        docs[row["id"]],
                        status=state,
                        total=Money(row["total_cents"]),
                        paid=Money(row["paid_cents"]),
                        credited=Money(row["credited_cents"]),
                        written_off=Money(row["written_off_cents"]),
                    )
                )
        return result

    def list_all(
        self, *, status: InvoiceStatus | None = None, period: DateRange | None = None
    ) -> list[Invoice]:
        where = (
            Where()
            .equals("status", status.value if status else None)
            .raw(
                "period_start >= ? AND period_start < ?",
                period.start.isoformat() if period else None,
                period.end.isoformat() if period else None,
            )
        )
        return self._invoices(f"{where.clause()} ORDER BY number", where.params)

    def list_for_subject(self, subject_kind: str, subject_id: str) -> list[Invoice]:
        """Every invoice raised against one contract or stay, oldest first."""
        return self._invoices(
            "WHERE subject_kind = ? AND subject_id = ? ORDER BY number",
            (subject_kind, subject_id),
        )

    def list_by_ids(self, invoice_ids: list[str]) -> list[Invoice]:
        if not invoice_ids:
            return []
        return self._invoices(
            "WHERE id IN (SELECT value FROM json_each(?)) ORDER BY number",
            (bound_list(invoice_ids),),
        )

    def lines_for(self, invoice_id: str) -> list[InvoiceLine]:
        rows = self._rows(
            f"SELECT {_LINE_COLUMNS} FROM invoice_lines WHERE invoice_id = ? ORDER BY ordinal",
            (invoice_id,),
        )
        return [_to_line(row) for row in rows]

    def mark_disputed(self, invoice_id: str, *, reason: str, on: date, actor: str) -> Invoice:
        """Put an invoice under dispute: no fee and no reminder until it is lifted."""
        invoice = self.get(invoice_id)
        update_row(
            self._connection,
            "invoices",
            key={"id": invoice_id},
            values={"disputed_on": on.isoformat(), "dispute_reason": reason},
        )
        return self._changed(
            "invoice.disputed",
            invoice,
            {"number": invoice.number, "reason": reason, "on": on.isoformat()},
            actor=actor,
        )

    def clear_dispute(
        self, invoice_id: str, *, actor: str, resolution: str = "", on: date | None = None
    ) -> Invoice:
        """Lift a dispute, keeping the day it was lifted and the words that answered it."""
        invoice = self.get(invoice_id)
        update_row(
            self._connection,
            "invoices",
            key={"id": invoice_id},
            values={
                "dispute_lifted_on": (on or self._clock.today()).isoformat(),
                "dispute_resolution": resolution.strip() or None,
            },
        )
        return self._changed(
            "invoice.dispute_lifted",
            invoice,
            {
                "number": invoice.number,
                "reason": invoice.dispute_reason,
                "resolution": resolution.strip(),
            },
            actor=actor,
        )

    def _changed(
        self,
        action: str,
        invoice: Invoice,
        detail: dict[str, object],
        *,
        actor: str,
    ) -> Invoice:
        """Record what changed about an invoice and hand back the row as it stands."""
        self.audit(action, "invoice", invoice.id, detail, actor=actor)
        return self.get(invoice.id)

    def issue(self, invoice_id: str, *, actor: str) -> Invoice:
        actor = require_actor(actor)
        invoice = self.get(invoice_id)
        if invoice.status is InvoiceStatus.ISSUED:
            return invoice
        if invoice.status is InvoiceStatus.VOID:
            raise ConflictError("a void invoice cannot be issued", invoice=invoice.number)
        today = self._clock.today()
        self._connection.execute(
            "UPDATE invoices SET status = 'issued', issued_on = ? WHERE id = ?",
            (today.isoformat(), invoice_id),
        )
        return self._changed(
            "invoice.issue",
            invoice,
            {"number": invoice.number, "total_cents": invoice.total.cents},
            actor=actor,
        )

    def _void_steps(self, invoice: Invoice) -> str:
        """Name each obstacle and a command that operates on the affected document."""
        steps = []
        on = self._clock.today()
        if invoice.paid.cents > 0:
            applied = Money(
                self._connection.execute(
                    "SELECT coalesce(sum(paid),0) FROM money_movements "
                    "WHERE invoice_id=? AND event='deposit'",
                    (invoice.id,),
                ).fetchone()[0]
            )
            if applied.cents:
                steps.append(
                    f"deposit applied: contract deposit unapply {invoice.subject_id} "
                    f"{invoice.number} --amount {applied} --on {on} --reason correction"
                )
            cash = invoice.paid - applied
            if cash.cents > 0:
                steps.append(
                    f"invoice with payments cannot be voided: payment refund "
                    f"--invoice {invoice.number} --amount {cash} --reason correction"
                )
        if invoice.credited.cents > 0:
            remainder = invoice.outstanding + invoice.paid
            action = (
                f"invoice credit --invoice {invoice.number} --amount {remainder} "
                f"--on {on} --reason correction"
                if remainder.cents > 0
                else f"invoice show {invoice.number}"
            )
            steps.append(f"invoice has been credited and cannot be voided: {action}")
        return "; ".join(steps)

    def void(self, invoice_id: str, *, reason: str, actor: str) -> Invoice:
        actor = require_actor(actor)
        invoice = self.get(invoice_id)
        if invoice.status is InvoiceStatus.VOID:
            return invoice
        if invoice.paid.cents > 0 or invoice.credited.cents > 0:
            raise ConflictError(
                self._void_steps(invoice),
                invoice=invoice.number,
                paid_cents=invoice.paid.cents,
                credited_cents=invoice.credited.cents,
            )
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("voiding an invoice needs a reason")
        self._connection.execute(
            # Old schemas require a non-null value for every void. Empty means never issued.
            "UPDATE invoices SET status='void', issued_on=coalesce(issued_on,''),"
            " voided_on=? WHERE id = ?",
            (self._clock.today().isoformat(), invoice_id),
        )
        return self._changed(
            "invoice.void",
            invoice,
            {"number": invoice.number, "reason": clean_reason},
            actor=actor,
        )

    def apply_payment(self, invoice_id: str, amount: Money) -> Invoice:
        """Move the paid total; only the payment repository calls this."""
        invoice = self.get(invoice_id)
        return self._add_to(invoice, "paid_cents", invoice.paid + amount)

    def release_payment(self, invoice_id: str, amount: Money) -> Invoice:
        """Take a reversed payment back off the paid total, never below nothing."""
        invoice = self.get(invoice_id)
        remaining = invoice.paid - amount
        if remaining.cents < 0:
            raise ValidationError(
                "that invoice never took that much",
                invoice=invoice.number,
                paid_cents=invoice.paid.cents,
                given_cents=amount.cents,
            )
        return self._add_to(invoice, "paid_cents", remaining)

    def apply_credit(self, invoice_id: str, amount: Money) -> Invoice:
        """Move the credited total; only the credit note repository calls this."""
        invoice = self.get(invoice_id)
        return self._add_to(invoice, "credited_cents", invoice.credited + amount)

    def _add_to(self, invoice: Invoice, column: str, total: Money) -> Invoice:
        """Write one of the running totals and hand back the invoice."""
        update_row(
            self._connection,
            "invoices",
            key={"id": invoice.id},
            values={column: total.cents},
        )
        return self.get(invoice.id)

    def clear_written_off(self, invoice_id: str, *, actor: str) -> Invoice:
        """Drop the written-off total after the ledger has taken the write-off back."""
        invoice = self.get(invoice_id)
        return self._add_to(invoice, "written_off_cents", Money.zero())

    def reduce_written_off(self, invoice_id: str, amount: Money, *, actor: str) -> Invoice:
        """Take an amount back off the written-off total, never below nothing."""
        invoice = self.get(invoice_id)
        remaining = invoice.written_off - amount
        return self._add_to(
            invoice,
            "written_off_cents",
            remaining if remaining.cents > 0 else Money.zero(),
        )

    def outstanding_total(self) -> Money:
        row = self._one(
            "SELECT coalesce(sum(total_cents - paid_cents - credited_cents "
            "- written_off_cents), 0) AS outstanding "
            "FROM invoices WHERE status = 'issued'"
        )
        return Money(integer(row, "outstanding"))

    def settled_as_of(self, day: date) -> dict[str, Money]:
        """How much of each invoice had been paid or credited by ``day``.

        A report that ages a past date cannot read today's balance: the money
        that arrived afterwards did not exist yet.
        """
        from sliphaven.store.money_days import movements

        rows = movements(
            self._connection,
            "SELECT id invoice_id,total_cents-outstanding settled FROM balances",
            through=day,
        )
        return {text(row, "invoice_id"): Money(integer(row, "settled")) for row in rows}

    def write_off(
        self,
        invoice_id: str,
        amount: Money,
        *,
        reason: str,
        written_on: date,
        actor: str,
    ) -> Invoice:
        """Give up on part of an invoice, with the reason and the day recorded."""
        actor = require_actor(actor)
        invoice = self.get(invoice_id)
        if invoice.status is not InvoiceStatus.ISSUED:
            raise ConflictError(
                "only an issued invoice can be written off",
                invoice=invoice.number,
                status=invoice.status.value,
            )
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("a write-off needs a reason")
        if amount.cents <= 0:
            raise ValidationError("a write-off must be positive", given=str(amount))
        require_bill_issued(invoice, written_on)
        if amount > invoice.outstanding:
            raise ConflictError(
                "a write-off cannot exceed what the invoice still owes",
                invoice=invoice.number,
                outstanding_cents=invoice.outstanding.cents,
                given_cents=amount.cents,
            )
        now = self._clock.now().isoformat()
        insert_row(
            self._connection,
            "write_offs",
            {
                "id": new_id("wrf", now=self._clock.now()),
                "invoice_id": invoice_id,
                "amount_cents": amount.cents,
                "reason": clean_reason,
                "written_on": written_on.isoformat(),
                "created_at": now,
            },
        )
        update_row(
            self._connection,
            "invoices",
            key={"id": invoice_id},
            values={"written_off_cents": (invoice.written_off + amount).cents},
        )
        LedgerRepository(self._connection, self._clock).post(
            [
                LedgerEntryInput(Account.BAD_DEBT, debit=amount),
                LedgerEntryInput(Account.RECEIVABLE, credit=amount),
            ],
            on=written_on,
            memo=f"Invoice {invoice.number} written off: {clean_reason}",
        )
        self.audit(
            "invoice.write_off",
            "invoice",
            invoice_id,
            {"number": invoice.number, "amount_cents": amount.cents, "reason": clean_reason},
            actor=actor,
        )
        return self.get(invoice_id)
