"""Jobs with steps still open, which is where a job is called finished with the painting not done.

A pontoon job is worked through in somebody's head: lift the boat, weld the bracket, paint it, put
the boat back. The office hears "done" and closes the job, and the painting is discovered in the
spring by the owner rather than in the week by the yard.

So this reads the jobs that are still open with steps on them that nobody ticked, oldest first.
It is not an accusation: a step ticked off the next morning is a yard that is working. A job whose
steps have been open for a month is a job somebody thinks is finished.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.spec.entities import WorkOrder, WorkStep
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.repositories.work_orders import WorkOrderRepository, WorkStepRepository


@dataclass(frozen=True, slots=True)
class OpenStepRow:
    """One job with steps still to do, and the steps themselves."""

    order: WorkOrder
    steps: tuple[WorkStep, ...]

    @property
    def open_steps(self) -> tuple[WorkStep, ...]:
        return tuple(step for step in self.steps if not step.done)

    @property
    def remaining(self) -> int:
        return len(self.open_steps)

    @property
    def next_step(self) -> str:
        """The first step nobody has ticked, which is what the contractor is asked about."""
        return self.open_steps[0].body if self.open_steps else ""

    @property
    def days_open(self) -> int:
        return (date.today() - self.order.opened_on).days


@dataclass(frozen=True, slots=True)
class OpenStepsReport:
    """Every job with a step nobody has ticked, longest-standing first."""

    rows: tuple[OpenStepRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def steps(self) -> int:
        return sum(row.remaining for row in self.rows)

    @property
    def oldest(self) -> int:
        return max((row.days_open for row in self.rows), default=0)


def build_open_steps(connection: sqlite3.Connection, clock: Clock) -> OpenStepsReport:
    """The jobs with steps still open, oldest job first, with the next step to ask about."""
    orders = WorkOrderRepository(connection, clock)
    steps = WorkStepRepository(connection, clock)
    rows: list[OpenStepRow] = []
    for order in orders.list_all():
        if order.status is WorkOrderStatus.CANCELLED:
            continue
        found = tuple(steps.for_order(order.id))
        if not found:
            continue
        row = OpenStepRow(order=order, steps=found)
        if row.remaining:
            rows.append(row)
    rows.sort(key=lambda row: row.days_open, reverse=True)
    return OpenStepsReport(rows=tuple(rows))
