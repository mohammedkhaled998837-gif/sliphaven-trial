"""Giving up on the debt that is never going to arrive.

Writing an invoice off is a decision, and one the office should make once for the
whole book rather than invoice by invoice at year end: the money that has been owed
for a year is not going to arrive in the next month, and carrying it as a
receivable makes every report about the marina's health a little less true.

The sweep refuses to decide for the office. It writes off what is older than the
age the office names, and it leaves alone an invoice the owner is disputing, because
that one is a question rather than a debt.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import Invoice
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.common import insert_row
from sliphaven.store.repositories.invoices import InvoiceRepository

MIN_REASON = 4


@dataclass(frozen=True, slots=True)
class WriteOffPlan:
    """One invoice and the amount given up on it, which a dry run can show too."""

    invoice: Invoice
    amount: Money


@dataclass(frozen=True, slots=True)
class WriteOffSweep:
    """What one pass over the book wrote off, and what it left where it was."""

    written: tuple[WriteOffPlan, ...]
    too_recent: tuple[str, ...]
    disputed: tuple[str, ...]
    dry_run: bool

    @property
    def total(self) -> Money:
        return Money.sum(plan.amount for plan in self.written)

    @property
    def count(self) -> int:
        return len(self.written)


def write_off_stale(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    older_than_days: int,
    reason: str,
    on: date,
    actor: str,
    dry_run: bool = False,
) -> WriteOffSweep:
    """Write off every issued invoice older than that many days, in one pass."""
    if older_than_days < 1:
        raise ValidationError(
            "an invoice has to be at least one day old to be written off",
            given=older_than_days,
        )
    clean = reason.strip()
    if len(clean) < MIN_REASON:
        raise ValidationError(
            "a write-off needs a reason somebody can act on", given=clean, shortest=MIN_REASON
        )
    cutoff = on - timedelta(days=older_than_days)
    invoices = InvoiceRepository(connection, clock)
    written: list[WriteOffPlan] = []
    too_recent: list[str] = []
    disputed: list[str] = []
    with transaction(connection):
        for invoice in invoices.list_all(status=InvoiceStatus.ISSUED):
            if invoice.outstanding.cents <= 0:
                continue
            if invoice.disputed:
                disputed.append(invoice.number)
                continue
            if (invoice.issued_on or invoice.period.end) > cutoff:
                too_recent.append(invoice.number)
                continue
            amount = invoice.outstanding
            if dry_run:
                written.append(WriteOffPlan(invoice=invoice, amount=amount))
                continue
            settled = invoices.write_off(
                invoice.id, amount, reason=clean, written_on=on, actor=actor
            )
            written.append(WriteOffPlan(invoice=settled, amount=amount))
    if not written and not dry_run:
        raise RuleViolation(
            "no invoice is old enough to write off at that age",
            older_than_days=older_than_days,
            too_recent=len(too_recent),
            disputed=len(disputed),
        )
    return WriteOffSweep(
        written=tuple(written),
        too_recent=tuple(too_recent),
        disputed=tuple(disputed),
        dry_run=dry_run,
    )


#: A reason short enough to be meaningless is not a reason.
MIN_REVERSE_REASON = 6


def _mark_reversed(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    cents: int,
    *,
    on: date,
    reason: str,
) -> int:
    """Mark write-off rows reversed, splitting the last one when only part is taken back.

    Returns what the recorded rows could not cover, so the caller can refuse. A split keeps
    the record honest: the row that still stands keeps its amount, and the part that was
    reversed is its own row with the day and the reason beside it.
    """
    rows = connection.execute(
        "SELECT id,origin_id,amount_cents,reason,written_on,created_at FROM write_offs"
        " WHERE invoice_id = ? AND reversed_on IS NULL ORDER BY written_on, id",
        (invoice_id,),
    ).fetchall()
    left = cents
    for row in rows:
        if left <= 0:
            break
        in_row = int(row["amount_cents"])
        if in_row <= left:
            connection.execute(
                "UPDATE write_offs SET reversed_on = ?, reverse_reason = ? WHERE id = ?",
                (on.isoformat(), reason, str(row["id"])),
            )
            left -= in_row
            continue
        connection.execute(
            "UPDATE write_offs SET amount_cents = ? WHERE id = ?",
            (in_row - left, str(row["id"])),
        )
        insert_row(
            connection,
            "write_offs",
            {
                "id": new_id("wrf", now=clock.now()),
                "invoice_id": invoice_id,
                "amount_cents": left,
                "origin_id": row["origin_id"] or row["id"],
                "reason": str(row["reason"]),
                "written_on": str(row["written_on"]),
                "created_at": str(row["created_at"]),
                "reversed_on": on.isoformat(),
                "reverse_reason": reason,
            },
        )
        left = 0
    return left


def reverse_write_off(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    amount: Money,
    *,
    reason: str,
    on: date,
    actor: str,
) -> Invoice:
    """Take a write-off back: the money is owed again, and the ledger says so.

    The decision to give up is kept on the record with the day it was taken back and the
    reason, because an auditor asks who stopped chasing and who started again. The invoice
    owes the money once more, so the receivable rises by the same amount the bad debt falls.
    """
    from sliphaven.spec.enums import Account
    from sliphaven.store.repositories.ledger import LedgerEntryInput, LedgerRepository

    clean = reason.strip()
    if len(clean) < MIN_REVERSE_REASON:
        raise ValidationError(
            "a reversal needs a reason somebody can read",
            given=clean,
            shortest=MIN_REVERSE_REASON,
        )
    if amount.cents <= 0:
        raise ValidationError("a reversal must be positive", given=str(amount))
    with transaction(connection):
        invoices = InvoiceRepository(connection, clock)
        invoice = invoices.get(invoice_id)
        if amount > invoice.written_off:
            raise ConflictError(
                "that is more than was ever written off on this invoice",
                invoice=invoice.number,
                written_off=str(invoice.written_off),
                given=str(amount),
            )
        uncovered = _mark_reversed(connection, clock, invoice_id, amount.cents, on=on, reason=clean)
        if uncovered > 0:
            raise ConflictError(
                "the recorded write-offs do not cover that amount",
                invoice=invoice.number,
                uncovered_cents=uncovered,
            )
        LedgerRepository(connection, clock).post(
            [
                LedgerEntryInput(Account.RECEIVABLE, debit=amount),
                LedgerEntryInput(Account.BAD_DEBT, credit=amount),
            ],
            on=on,
            memo=f"write-off reversed on invoice {invoice.number}: {clean}",
        )
        return invoices.reduce_written_off(invoice_id, amount, actor=actor)
