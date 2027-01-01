"""Every payment plan on the book, and how each one is going.

A plan is only worth writing down if somebody reads it. This report is the list the
office works through when it chases money: whose plan is on track, whose has slipped,
how much should have come in by now, and which day is next. It reads the schedule as
it was agreed and the money as it actually arrived, so the two are never confused.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.instalments import PlanView, plan_for
from sliphaven.money import Money
from sliphaven.store.repositories.common import text
from sliphaven.store.repositories.plans import PlanRepository


@dataclass(frozen=True, slots=True)
class PlanStanding:
    """One plan, the owner behind it, and where it stands on a day."""

    owner_name: str
    view: PlanView

    @property
    def number(self) -> str:
        return self.view.invoice.number


@dataclass(frozen=True, slots=True)
class PlanReport:
    on: date
    rows: tuple[PlanStanding, ...]

    @property
    def behind(self) -> tuple[PlanStanding, ...]:
        return tuple(row for row in self.rows if not row.view.on_track)

    @property
    def behind_total(self) -> Money:
        return Money.sum(row.view.behind for row in self.rows)

    @property
    def due_total(self) -> Money:
        return Money.sum(row.view.due_by_now for row in self.rows)


def _owner_of(connection: sqlite3.Connection, invoice_id: str) -> str:
    row = connection.execute(
        "SELECT o.name AS owner_name FROM invoices i"
        " JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id"
        " JOIN owners o ON o.id = json_extract(i.terms,'$.owner') WHERE i.id = ?"
        " UNION ALL "
        "SELECT o.name AS owner_name FROM invoices i"
        " JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id"
        " JOIN owners o ON o.id = s.owner_id WHERE i.id = ?",
        (invoice_id, invoice_id),
    ).fetchone()
    return "unknown owner" if row is None else text(row, "owner_name")


def build_plan_report(connection: sqlite3.Connection, clock: Clock, *, on: date) -> PlanReport:
    """Every plan on the book as it stands on that day, most behind first."""
    standings: list[PlanStanding] = []
    for plan in PlanRepository(connection, clock).list_all():
        view = plan_for(connection, clock, plan.invoice_id, on=on)
        if view is None or view.plan.id != plan.id:
            continue
        standings.append(PlanStanding(owner_name=_owner_of(connection, plan.invoice_id), view=view))
    standings.sort(key=lambda row: (-row.view.behind.cents, row.number))
    return PlanReport(on=on, rows=tuple(standings))


@dataclass(frozen=True, slots=True)
class LatePlan:
    """One plan behind schedule, with the number the office says out loud."""

    owner_name: str
    invoice_number: str
    instalments: int
    met: int
    behind: Money
    days_late: int


def late_plans(report: PlanReport) -> list[LatePlan]:
    """The plans behind schedule, the longest wait first.

    A plan that has slipped is not a debt to chase with the ladder; it is a conversation, and the
    order of the list is who has been waiting longest.
    """
    from sliphaven.domain.instalments import days_late_on_plan

    rows: list[LatePlan] = []
    for standing in report.behind:
        view = standing.view
        met = 0
        left = view.paid.cents
        for instalment in sorted(view.instalments, key=lambda item: (item.due_on, item.ordinal)):
            if left >= instalment.amount.cents:
                left -= instalment.amount.cents
                met += 1
        rows.append(
            LatePlan(
                owner_name=standing.owner_name,
                invoice_number=standing.number,
                instalments=len(view.instalments),
                met=met,
                behind=view.behind,
                days_late=days_late_on_plan(view),
            )
        )
    rows.sort(key=lambda row: (-row.days_late, -row.behind.cents, row.owner_name))
    return rows
