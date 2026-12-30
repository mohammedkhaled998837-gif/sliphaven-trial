"""Dockside work: opening a job, closing it, and adding up what it cost.

A work order is the marina's own cost, not a guest charge, so it never touches
an invoice. What it does touch is the berth: opening a job can close the berth
for the days the work runs, and the availability rules then keep boats off it
without anyone remembering to set the berth out of service by hand.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import WorkOrder
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository, WorkStepRepository


def open_work_order(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    summary: str,
    opened_on: date,
    actor: str,
    berth_id: str | None = None,
    dock_id: str | None = None,
    contractor: str | None = None,
    due_on: date | None = None,
    closed_for: DateRange | None = None,
    estimate: Money | None = None,
) -> WorkOrder:
    """Record a job, and close the berth or dock for the days it runs."""
    with transaction(connection):
        if berth_id is not None:
            BerthRepository(connection, clock).get(berth_id)
        if dock_id is not None:
            DockRepository(connection, clock).get(dock_id)
        closure_id = None
        if closed_for is not None:
            if berth_id is None and dock_id is None:
                raise RuleViolation(
                    "only a berth or a dock can be closed for work",
                    summary=summary,
                )
            closure = ClosureRepository(connection, clock).create(
                period=closed_for,
                reason=f"work order: {summary.strip()}",
                berth_id=berth_id,
                dock_id=dock_id,
                actor=actor,
            )
            closure_id = closure.id
        return WorkOrderRepository(connection, clock).create(
            summary=summary,
            opened_on=opened_on,
            actor=actor,
            berth_id=berth_id,
            dock_id=dock_id,
            contractor=contractor,
            due_on=due_on,
            closure_id=closure_id,
            estimate=estimate,
        )


def close_work_order(
    connection: sqlite3.Connection,
    clock: Clock,
    work_id: str,
    *,
    actor: str,
    status: WorkOrderStatus,
    completed_on: date | None = None,
    cost: Money | None = None,
    anyway: bool = False,
) -> WorkOrder:
    """Finish a job and record what it cost.

    Finishing leaves the closure where it is: the berth really was shut for
    those days and the reports should still say so. Calling the job off removes
    it, because nothing happened and the berth was never really out of service.
    """
    with transaction(connection):
        orders = WorkOrderRepository(connection, clock)
        work = orders.get(work_id)
        if work.was_billed:
            # The owner has already been charged for this job, so it happened: calling it off
            # would leave a charge on their bill for work the book says never took place.
            raise RuleViolation(
                "that job was billed, so it cannot be called off",
                work_order=work.id,
                invoice_id=work.invoice_id or "",
            )
        if status is WorkOrderStatus.DONE and not anyway:
            left = [
                step
                for step in WorkStepRepository(connection, clock).for_order(work_id)
                if not step.done
            ]
            if left:
                # A job is closed on the yard's word, and the steps are the contractor's list:
                # closing one with steps open is how the painting is found in the spring.
                raise RuleViolation(
                    "that job still has steps nobody has ticked",
                    work_order=work_id,
                    steps=[step.body for step in left],
                )
        closed = orders.close(
            work_id,
            status=status,
            completed_on=completed_on,
            cost=cost if cost is not None else Money.zero(),
            actor=actor,
        )
        if status is WorkOrderStatus.CANCELLED and work.closure_id is not None:
            orders.clear_closure(work_id, actor=actor)
            ClosureRepository(connection, clock).remove(work.closure_id, actor=actor)
        return closed


@dataclass(frozen=True, slots=True)
class MaintenanceLine:
    """What one berth, one dock or the marina itself cost in the period."""

    target: str
    jobs: int
    cost: Money


def maintenance_spend(connection: sqlite3.Connection, period: DateRange) -> list[MaintenanceLine]:
    """Repair money per berth and dock for the jobs finished in the period."""
    rows = connection.execute(
        """
        SELECT COALESCE(b.code, d.code, 'marina') AS target,
               COUNT(*) AS jobs,
               SUM(w.cost_cents) AS cost_cents
        FROM work_orders w
        LEFT JOIN berths b ON b.id = w.berth_id
        LEFT JOIN docks d ON d.id = w.dock_id
        WHERE w.status = ? AND w.completed_on >= ? AND w.completed_on < ?
        GROUP BY target
        ORDER BY cost_cents DESC, target
        """,
        (WorkOrderStatus.DONE.value, period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return [
        MaintenanceLine(
            target=str(row["target"]), jobs=int(row["jobs"]), cost=Money(int(row["cost_cents"]))
        )
        for row in rows
    ]


@dataclass(frozen=True, slots=True)
class ContractorLine:
    """What one contractor was paid for the jobs finished in the period."""

    contractor: str
    jobs: int
    cost: Money
    estimate: Money

    @property
    def over(self) -> Money:
        """What the work cost beyond what it was estimated at."""
        return self.cost - self.estimate


def contractor_spend(connection: sqlite3.Connection, period: DateRange) -> list[ContractorLine]:
    """Repair money per contractor, with the estimate it was opened at beside the cost.

    The dock report says where the money went. This says who did the work and whether the work
    came in at what it was quoted, which is the conversation the office has before the next job.
    """
    rows = connection.execute(
        """
        SELECT coalesce(nullif(trim(w.contractor), ''), 'the yard') AS contractor,
               count(*) AS jobs,
               coalesce(sum(w.cost_cents), 0) AS cost_cents,
               coalesce(sum(w.estimate_cents), 0) AS estimate_cents
        FROM work_orders w
        WHERE w.status = ? AND w.completed_on >= ? AND w.completed_on < ?
        GROUP BY contractor
        ORDER BY cost_cents DESC, contractor
        """,
        (WorkOrderStatus.DONE.value, period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return [
        ContractorLine(
            contractor=str(row["contractor"]),
            jobs=int(row["jobs"]),
            cost=Money(int(row["cost_cents"])),
            estimate=Money(int(row["estimate_cents"])),
        )
        for row in rows
    ]
