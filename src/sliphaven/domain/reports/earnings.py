"""Who still owes money, and how much of it is on a plan the owner is keeping to.

The totals read the same tables the ledger is posted from, so what is owed here matches the
receivable the trial balance carries.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.clock import SystemClock
from sliphaven.domain.instalments import plan_for
from sliphaven.money import Money
from sliphaven.store.repositories.common import integer, text
from sliphaven.store.repositories.plans import PlanRepository


@dataclass(frozen=True, slots=True)
class ArrearsRow:
    owner_id: str
    owner_name: str
    invoice_count: int
    outstanding: Money
    on_plan: Money = field(default_factory=Money.zero)

    @property
    def uncovered(self) -> Money:
        """What is owed outside an arrangement the owner is keeping to."""
        return self.outstanding - self.on_plan


def _kept_plan_totals(connection: sqlite3.Connection, *, as_of: date | None) -> dict[str, Money]:
    """What each owner owes on invoices covered by a plan they are keeping to.

    Arrears split in two for the office: money nobody has arranged to pay, and money
    inside an arrangement that is being kept. The second is not a chase, and treating
    it like one is how a marina loses a customer who was paying.
    """
    day = as_of or date.today()
    totals: dict[str, Money] = {}
    plans = PlanRepository(connection, SystemClock()).list_all()
    for plan in plans:
        view = plan_for(connection, SystemClock(), plan.invoice_id, on=day)
        if view is None or not view.on_track:
            continue
        owner = connection.execute(
            "SELECT o.id AS owner_id FROM invoices i"
            " JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id"
            " JOIN owners o ON o.id = c.owner_id WHERE i.id = ?"
            " UNION ALL "
            "SELECT o.id AS owner_id FROM invoices i"
            " JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id"
            " JOIN owners o ON o.id = s.owner_id WHERE i.id = ?",
            (plan.invoice_id, plan.invoice_id),
        ).fetchone()
        if owner is None:
            continue
        owner_id = text(owner, "owner_id")
        totals[owner_id] = totals.get(owner_id, Money.zero()) + view.invoice.outstanding
    return totals


def arrears_by_owner(
    connection: sqlite3.Connection, *, as_of: date | None = None
) -> list[ArrearsRow]:
    """Owners with money still owed, largest balance first.

    ``as_of`` answers what was owed on that day: only the payments, credits and
    write-offs recorded up to it count. Without it the answer is the balance as
    it stands now.
    """
    day = (as_of or date.max).isoformat()
    rows = connection.execute(
        """
        SELECT o.id AS owner_id, o.name AS owner_name,
               count(DISTINCT i.id) AS invoice_count,
               sum(i.total_cents - coalesce(p.settled, 0) - coalesce(c.settled, 0)
                   - coalesce(w.settled, 0)) AS outstanding
          FROM invoices i
          JOIN owners o ON o.id = coalesce(
                 (SELECT owner_id FROM contracts
                   WHERE i.subject_kind = 'contract' AND id = i.subject_id),
                 (SELECT owner_id FROM stays
                   WHERE i.subject_kind = 'stay' AND id = i.subject_id))
          LEFT JOIN (SELECT invoice_id, sum(amount_cents) AS settled FROM payments
                      WHERE received_on <= ? GROUP BY invoice_id) p ON p.invoice_id = i.id
          LEFT JOIN (SELECT invoice_id, sum(amount_cents) AS settled FROM credit_notes
                      WHERE issued_on <= ? GROUP BY invoice_id) c ON c.invoice_id = i.id
          LEFT JOIN (SELECT invoice_id, sum(amount_cents) AS settled FROM write_offs
                      WHERE written_on <= ? GROUP BY invoice_id) w ON w.invoice_id = i.id
         WHERE i.status = 'issued'
         GROUP BY o.id, o.name
        HAVING sum(i.total_cents - coalesce(p.settled, 0) - coalesce(c.settled, 0)
                   - coalesce(w.settled, 0)) > 0
         ORDER BY outstanding DESC, owner_name
        """,
        (day, day, day),
    ).fetchall()
    kept = _kept_plan_totals(connection, as_of=as_of)
    merged: dict[str, ArrearsRow] = {}
    for row in rows:
        owner_id = text(row, "owner_id")
        existing = merged.get(owner_id)
        count = integer(row, "invoice_count")
        outstanding = Money(integer(row, "outstanding"))
        if existing is None:
            merged[owner_id] = ArrearsRow(
                owner_id=owner_id,
                owner_name=text(row, "owner_name"),
                invoice_count=count,
                outstanding=outstanding,
                on_plan=kept.get(owner_id, Money.zero()),
            )
        else:
            merged[owner_id] = ArrearsRow(
                owner_id=owner_id,
                owner_name=existing.owner_name,
                invoice_count=existing.invoice_count + count,
                on_plan=kept.get(owner_id, Money.zero()),
                outstanding=existing.outstanding + outstanding,
            )
    return sorted(merged.values(), key=lambda row: (-row.outstanding.cents, row.owner_name))
