"""Invoices past the day they were due.

An invoice is due the number of days the marina's grace period allows after it
was issued. This report is the list the office works through when it chases
money: oldest debt first, with how many days late it is and who owes it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.money import Money
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class OverdueInvoice:
    invoice_id: str
    number: str
    owner_name: str
    due_on: date
    days_late: int
    outstanding: Money


def overdue_invoices(
    connection: sqlite3.Connection,
    *,
    today: date,
    grace_days: int,
) -> list[OverdueInvoice]:
    """Issued invoices still owing money after the grace period, oldest first."""
    rows = connection.execute(
        """
        SELECT i.id AS invoice_id, i.number, i.issued_on, i.total_cents, i.paid_cents,
               i.credited_cents, i.written_off_cents, o.name AS owner_name
          FROM invoices i
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          JOIN owners o ON o.id = coalesce(c.owner_id, s.owner_id)
         WHERE i.status = ?
         ORDER BY i.issued_on, i.number
        """,
        (InvoiceStatus.ISSUED.value,),
    ).fetchall()
    found: list[OverdueInvoice] = []
    for row in rows:
        outstanding = Money(
            integer(row, "total_cents")
            - integer(row, "paid_cents")
            - integer(row, "credited_cents")
            - integer(row, "written_off_cents")
        )
        issued = opt_text(row, "issued_on")
        if outstanding.is_zero or issued is None:
            continue
        due_on = date.fromisoformat(issued) + timedelta(days=grace_days)
        if due_on >= today:
            continue
        found.append(
            OverdueInvoice(
                invoice_id=text(row, "invoice_id"),
                number=text(row, "number"),
                owner_name=text(row, "owner_name"),
                due_on=due_on,
                days_late=(today - due_on).days,
                outstanding=outstanding,
            )
        )
    found.sort(key=lambda item: item.days_late, reverse=True)
    return found
