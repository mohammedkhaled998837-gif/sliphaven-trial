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
from sliphaven.store.money_days import movements, open_amounts
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class OverdueInvoice:
    invoice_id: str
    number: str
    owner_name: str
    due_on: date
    days_late: int
    outstanding: Money
    later: list[tuple[int, int]]
    principal: Money


def overdue_invoices(
    connection: sqlite3.Connection,
    *,
    today: date,
    grace_days: int,
) -> list[OverdueInvoice]:
    """Issued invoices still owing money after the grace period, oldest first."""
    rows = movements(
        connection,
        """
        SELECT i.id AS invoice_id, i.number, o.name AS owner_name
          FROM balances i JOIN owners o ON o.id = i.owner_id
         ORDER BY i.issued_on, i.number
        """,
        through=today,
    )
    found: list[OverdueInvoice] = []
    portions = open_amounts(connection, today, by_issue=True)
    cutoff = today - timedelta(days=grace_days)
    for row in rows:
        due = [part for part in portions.get(row["invoice_id"], []) if part[0] < cutoff]
        if not due:
            continue
        first = due[0][0]
        due_on = first + timedelta(days=grace_days)
        outstanding = Money(sum(amount for _, _, amount in due))
        found.append(
            OverdueInvoice(
                invoice_id=text(row, "invoice_id"),
                number=text(row, "number"),
                owner_name=text(row, "owner_name"),
                due_on=due_on,
                days_late=(today - due_on).days,
                outstanding=outstanding,
                principal=Money(sum(amount for _, kind, amount in due if kind != "late_fee")),
                later=[
                    (amount, (day - first).days)
                    for day, kind, amount in reversed(due)
                    if day > first and kind != "late_fee"
                ],
            )
        )
    found.sort(key=lambda item: item.days_late, reverse=True)
    return found
