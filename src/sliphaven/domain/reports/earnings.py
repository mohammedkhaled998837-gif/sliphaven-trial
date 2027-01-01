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
from sliphaven.store.money_days import movements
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
    day = as_of or SystemClock().today()
    totals: dict[str, Money] = {}
    plans = PlanRepository(connection, SystemClock()).list_all()
    for plan in plans:
        view = plan_for(connection, SystemClock(), plan.invoice_id, on=day)
        if view is None or view.plan.id != plan.id or not view.on_track:
            continue
        owner = connection.execute(
            "SELECT o.id AS owner_id FROM invoices i"
            " JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id"
            " JOIN owners o ON o.id = json_extract(i.terms,'$.owner') WHERE i.id = ?"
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
    rows = movements(
        connection,
        """
        SELECT o.id owner_id, o.name owner_name, count(*) invoice_count,
               sum(outstanding) outstanding
        FROM balances i JOIN owners o ON o.id=i.owner_id
        WHERE outstanding>0 GROUP BY o.id ORDER BY outstanding DESC,owner_name
        """,
        through=as_of,
    )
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
