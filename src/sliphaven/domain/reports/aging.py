"""How old the money owed to the marina is.

Buckets are the standard 30/60/90 ladder measured from the issue date, and an
invoice only appears once it is issued with something still outstanding.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import CreditNote, Invoice, Payment
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.money_days import open_amounts

BUCKETS: tuple[str, ...] = ("0-30", "31-60", "61-90", "90+")


@dataclass(frozen=True, slots=True)
class AgedInvoice:
    invoice: Invoice
    days_overdue: int
    bucket: str
    owed: Money


@dataclass(frozen=True, slots=True)
class AgingReport:
    as_of: date
    rows: tuple[AgedInvoice, ...]
    buckets: dict[str, Money]

    @property
    def total(self) -> Money:
        return Money.sum(self.buckets.values())


def bucket_for(days_overdue: int) -> str:
    if days_overdue <= 30:
        return "0-30"
    if days_overdue <= 60:
        return "31-60"
    if days_overdue <= 90:
        return "61-90"
    return "90+"


def build_aging(
    invoices: Iterable[Invoice],
    as_of: date,
    *,
    settled: Mapping[str, Money] | None = None,
) -> AgingReport:
    """Age what was still owed on ``as_of``, not what is owed today.

    ``settled`` carries how much each invoice had been paid or credited by that
    day; without it the report can only use the balance as it stands now.
    """
    if not isinstance(as_of, date):
        raise ValidationError("aging needs a date to age against", given=repr(as_of))
    rows: list[AgedInvoice] = []
    for invoice in invoices:
        if invoice.status is not InvoiceStatus.ISSUED:
            continue
        owed = (
            invoice.total - settled.get(invoice.id, Money.zero())
            if settled is not None
            else invoice.outstanding
        )
        if owed.cents <= 0 or invoice.issued_on is None:
            continue
        days = (as_of - invoice.issued_on).days
        rows.append(
            AgedInvoice(invoice=invoice, days_overdue=days, bucket=bucket_for(days), owed=owed)
        )
    rows.sort(key=lambda row: (-row.days_overdue, row.invoice.number))
    buckets: dict[str, Money] = {name: Money.zero() for name in BUCKETS}
    for row in rows:
        buckets[row.bucket] = buckets[row.bucket] + row.owed
    return AgingReport(as_of=as_of, rows=tuple(rows), buckets=buckets)


def settled_by_invoice(
    payments: Iterable[Payment],
    credits: Iterable[CreditNote],
    as_of: date,
) -> dict[str, Money]:
    """How much each invoice had been settled by a day, for ageing at that day.

    Only money that had arrived by then counts: a payment dated after the day the office
    is asking about cannot have reduced what was owed on it.
    """
    settled: dict[str, Money] = {}
    for payment in payments:
        if payment.received_on > as_of:
            continue
        settled[payment.invoice_id] = settled.get(payment.invoice_id, Money.zero()) + (
            payment.amount
        )
    for note in credits:
        if note.issued_on > as_of:
            continue
        settled[note.invoice_id] = settled.get(note.invoice_id, Money.zero()) + note.amount
    return settled


def aged_at(connection: sqlite3.Connection, invoices: Iterable[Invoice], on: date) -> AgingReport:
    """Age each increase separately. Settlements discharge the oldest balance first."""
    documents = {invoice.id: invoice for invoice in invoices}
    parts = []
    for key, charges in open_amounts(connection, on).items():
        if key not in documents:
            continue
        daily: dict[date, int] = {}
        for day, _, amount in charges:
            daily[day] = daily.get(day, 0) + amount
        for day, amount in daily.items():
            parts.append(
                replace(
                    documents[key],
                    status=InvoiceStatus.ISSUED,
                    issued_on=day,
                    total=Money(amount),
                    paid=Money.zero(),
                    credited=Money.zero(),
                    written_off=Money.zero(),
                )
            )
    return build_aging(parts, on)
