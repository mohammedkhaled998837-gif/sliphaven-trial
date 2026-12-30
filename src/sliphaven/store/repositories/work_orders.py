"""Work orders: the dock's own jobs, with the money and the downtime attached."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import WorkOrder, WorkStep
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.repositories.common import (
    Audited,
    Where,
    integer,
    opt_text,
    require_actor,
    text,
    update_row,
)

_COLUMNS = (
    "id, berth_id, dock_id, summary, contractor, status, opened_on, due_on, "
    "completed_on, cost_cents, estimate_cents, closure_id, created_at, updated_at,"
    " billed_cents, billed_on, invoice_id, bill_reason"
)


def _to_work_order(row: sqlite3.Row) -> WorkOrder:
    completed = opt_text(row, "completed_on")
    due = opt_text(row, "due_on")
    billed_on = opt_text(row, "billed_on")
    return WorkOrder(
        id=text(row, "id"),
        summary=text(row, "summary"),
        status=WorkOrderStatus.parse(text(row, "status")),
        opened_on=date.fromisoformat(text(row, "opened_on")),
        berth_id=opt_text(row, "berth_id"),
        dock_id=opt_text(row, "dock_id"),
        contractor=opt_text(row, "contractor"),
        due_on=date.fromisoformat(due) if due else None,
        completed_on=date.fromisoformat(completed) if completed else None,
        cost=Money(int(row["cost_cents"])),
        closure_id=opt_text(row, "closure_id"),
        estimate=Money(int(row["estimate_cents"])),
        billed=Money(int(row["billed_cents"])),
        billed_on=date.fromisoformat(billed_on) if billed_on else None,
        invoice_id=opt_text(row, "invoice_id"),
        bill_reason=opt_text(row, "bill_reason") or "",
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


class WorkOrderRepository(Audited):
    def create(
        self,
        *,
        summary: str,
        opened_on: date,
        actor: str,
        berth_id: str | None = None,
        dock_id: str | None = None,
        contractor: str | None = None,
        due_on: date | None = None,
        closure_id: str | None = None,
        estimate: Money | None = None,
    ) -> WorkOrder:
        actor = require_actor(actor)
        clean_summary = summary.strip()
        if not clean_summary:
            raise ValidationError("a work order needs a summary")
        if berth_id is not None and dock_id is not None:
            raise ValidationError("a work order is for one berth or one dock, not both")
        if due_on is not None and due_on < opened_on:
            raise ValidationError(
                "a job cannot be due before it is opened",
                opened_on=opened_on.isoformat(),
                due_on=due_on.isoformat(),
            )
        quoted = estimate if estimate is not None else Money.zero()
        if quoted.is_negative:
            raise ValidationError("an estimate cannot be negative", given=str(quoted))
        stamp = self._clock.now().isoformat()
        work_id = new_id("wo", now=self._clock.now())
        self._connection.execute(
            "INSERT INTO work_orders (id, berth_id, dock_id, summary, contractor, status,"
            " opened_on, due_on, completed_on, cost_cents, estimate_cents, closure_id,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                work_id,
                berth_id,
                dock_id,
                clean_summary,
                contractor.strip() if contractor else None,
                WorkOrderStatus.OPEN.value,
                opened_on.isoformat(),
                due_on.isoformat() if due_on else None,
                None,
                0,
                quoted.cents,
                closure_id,
                stamp,
                stamp,
            ),
        )
        self.audit(
            "work_order.open",
            "work_order",
            work_id,
            {
                "summary": clean_summary,
                "berth_id": berth_id,
                "dock_id": dock_id,
                "estimate_cents": quoted.cents,
            },
            actor=actor,
        )
        return self.get(work_id)

    def get(self, work_id: str) -> WorkOrder:
        row = self._row(f"SELECT {_COLUMNS} FROM work_orders WHERE id = ?", (work_id,))
        if row is None:
            raise NotFoundError("no work order with that id", work_order=work_id)
        return _to_work_order(row)

    def list_all(
        self,
        *,
        status: WorkOrderStatus | None = None,
        berth_id: str | None = None,
        dock_id: str | None = None,
    ) -> list[WorkOrder]:
        where = (
            Where()
            .equals("status", status.value if status else None)
            .equals("berth_id", berth_id)
            .equals("dock_id", dock_id)
        )
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM work_orders{where.clause()} ORDER BY opened_on, id",
            where.params,
        )
        return [_to_work_order(row) for row in rows]

    def mark_billed(
        self,
        work_id: str,
        *,
        amount: Money,
        invoice_id: str,
        reason: str,
        on: date,
        actor: str,
    ) -> WorkOrder:
        """Write down that a finished job reached an owner's invoice, and for how much."""
        actor = require_actor(actor)
        work = self.get(work_id)
        if work.was_billed:
            raise ValidationError(
                "that job has already been billed", work_order=work_id, invoice=work.invoice_id
            )
        update_row(
            self._connection,
            "work_orders",
            key={"id": work_id},
            values={
                "billed_cents": amount.cents,
                "billed_on": on.isoformat(),
                "invoice_id": invoice_id,
                "bill_reason": reason,
                "updated_at": self._clock.now().isoformat(),
            },
        )
        self.audit(
            "work.billed",
            "work_order",
            work_id,
            {
                "invoice_id": invoice_id,
                "billed_cents": amount.cents,
                "cost_cents": work.cost.cents,
                "reason": reason,
            },
            actor=actor,
        )
        return self.get(work_id)

    def assign(
        self, work_id: str, contractor: str | None, *, due_on: date | None = None, actor: str
    ) -> WorkOrder:
        """Name the contractor on a job, and optionally the day it is promised for.

        An open job with nobody against it is a job that waits for whoever walks past. Naming the
        contractor puts a name on the sheet, and the due day is what the office chases instead of
        the job quietly ageing in the list. Passing no contractor takes the name back off.
        """
        actor = require_actor(actor)
        work = self.get(work_id)
        if not work.is_open:
            raise ValidationError("a closed work order cannot be reassigned", work_order=work_id)
        clean = (contractor or "").strip() or None
        if clean is not None and len(clean) < 3:
            raise ValidationError("a contractor needs a name somebody can read", given=clean)
        values: dict[str, object] = {
            "contractor": clean,
            "updated_at": self._clock.now().isoformat(),
        }
        if due_on is not None:
            if due_on < work.opened_on:
                raise ValidationError(
                    "a job cannot be promised for before it was opened",
                    opened_on=work.opened_on.isoformat(),
                    due_on=due_on.isoformat(),
                )
            values["due_on"] = due_on.isoformat()
        update_row(self._connection, "work_orders", key={"id": work_id}, values=values)
        self.audit(
            "work_order.assign",
            "work_order",
            work_id,
            {
                "contractor": clean,
                **({} if due_on is None else {"due_on": due_on.isoformat()}),
            },
            actor=actor,
        )
        return self.get(work_id)

    def close(
        self,
        work_id: str,
        *,
        status: WorkOrderStatus,
        completed_on: date | None,
        cost: Money,
        actor: str,
    ) -> WorkOrder:
        """Finish a job, whether it was done or called off."""
        actor = require_actor(actor)
        work = self.get(work_id)
        if not work.is_open:
            raise ValidationError("that work order is already closed", work_order=work_id)
        if status is WorkOrderStatus.OPEN:
            raise ValidationError("closing a work order needs a closing status")
        if status is WorkOrderStatus.DONE and completed_on is None:
            raise ValidationError("a finished job needs the day it finished")
        if cost.is_negative:
            raise ValidationError("a work order cannot cost a negative amount", given=str(cost))
        update_row(
            self._connection,
            "work_orders",
            key={"id": work_id},
            values={
                "status": status.value,
                "completed_on": completed_on.isoformat() if completed_on else None,
                "cost_cents": cost.cents,
                "updated_at": self._clock.now().isoformat(),
            },
        )
        self.audit(
            "work_order.close",
            "work_order",
            work_id,
            {"status": status.value, "cost_cents": cost.cents},
            actor=actor,
        )
        return self.get(work_id)

    def promise(self, work_id: str, due_on: date, *, actor: str) -> WorkOrder:
        """Move the day a job is promised for, without touching who is doing it.

        The contractor rings to say Thursday is not going to happen. Reassigning the job to move
        the date would take their name off it and leave nobody on the sheet, which is how a job gets
        lost between two people who both thought the other had it.
        """
        actor = require_actor(actor)
        work = self.get(work_id)
        if not work.is_open:
            raise ValidationError(
                "a closed work order cannot be promised again", work_order=work_id
            )
        if due_on < work.opened_on:
            raise ValidationError(
                "a job cannot be promised for before it was opened",
                opened_on=work.opened_on.isoformat(),
                due_on=due_on.isoformat(),
            )
        if work.due_on == due_on:
            raise ValidationError("that job is already promised for that day", work_order=work_id)
        update_row(
            self._connection,
            "work_orders",
            key={"id": work_id},
            values={"due_on": due_on.isoformat(), "updated_at": self._clock.now().isoformat()},
        )
        self.audit(
            "work_order.promise",
            "work_order",
            work_id,
            {
                "was": work.due_on.isoformat() if work.due_on else None,
                "now": due_on.isoformat(),
            },
            actor=actor,
        )
        return self.get(work_id)

    def reopen(self, work_id: str, *, reason: str, actor: str) -> WorkOrder:
        """Put a closed job back on the open list, because it was not done after all.

        A job closed by mistake, or closed as done and then found still leaking, is the one case the
        open list has to be able to take back. The cost that was recorded stays where it is as the
        cost so far, and the reason says why the job is open again.
        """
        actor = require_actor(actor)
        work = self.get(work_id)
        if work.is_open:
            raise ValidationError("that work order is already open", work_order=work_id)
        clean = reason.strip()
        if len(clean) < 4:
            raise ValidationError("reopening a job needs a reason somebody can read", given=clean)
        update_row(
            self._connection,
            "work_orders",
            key={"id": work_id},
            values={
                "status": WorkOrderStatus.OPEN.value,
                "completed_on": None,
                "updated_at": self._clock.now().isoformat(),
            },
        )
        self.audit(
            "work_order.reopen",
            "work_order",
            work_id,
            {"was": work.status.value, "reason": clean, "cost_cents": work.cost.cents},
            actor=actor,
        )
        return self.get(work_id)

    def clear_closure(self, work_id: str, *, actor: str) -> WorkOrder:
        """Drop the link to a closure before the closure itself goes."""
        actor = require_actor(actor)
        update_row(
            self._connection,
            "work_orders",
            key={"id": work_id},
            values={"closure_id": None, "updated_at": self._clock.now().isoformat()},
        )
        self.audit("work_order.unlink", "work_order", work_id, {}, actor=actor)
        return self.get(work_id)


_STEP_COLUMNS = "id, work_order_id, ordinal, body, done_on, created_at"


def _to_step(row: sqlite3.Row) -> WorkStep:
    done = opt_text(row, "done_on")
    return WorkStep(
        id=text(row, "id"),
        work_order_id=text(row, "work_order_id"),
        ordinal=integer(row, "ordinal"),
        body=text(row, "body"),
        done_on=date.fromisoformat(done) if done else None,
        created_at=text(row, "created_at"),
    )


class WorkStepRepository(Audited):
    """The steps a dockside job is worked through, in the order the contractor does them."""

    def add(self, work_order_id: str, body: str, *, actor: str) -> WorkStep:
        """Put the next step on a job, numbered after the ones already there."""
        actor = require_actor(actor)
        clean = body.strip()
        if len(clean) < 3:
            raise ValidationError("a step has to say what is done", given=clean)
        order = WorkOrderRepository(self._connection, self._clock).get(work_order_id)
        if order.status is WorkOrderStatus.CANCELLED:
            raise ConflictError("that job was called off", work=work_order_id)
        ordinal = len(self.for_order(work_order_id)) + 1
        step = WorkStep(
            id=new_id("wst", now=self._clock.now()),
            work_order_id=work_order_id,
            ordinal=ordinal,
            body=clean,
            done_on=None,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO work_steps (id, work_order_id, ordinal, body, done_on, created_at)"
            " VALUES (?, ?, ?, ?, NULL, ?)",
            (step.id, work_order_id, ordinal, clean, step.created_at),
        )
        self.audit(
            "work.step",
            "work_order",
            work_order_id,
            {"ordinal": ordinal, "body": clean},
            actor=actor,
        )
        return step

    def for_order(self, work_order_id: str) -> list[WorkStep]:
        """Every step of one job, in the order it is worked through."""
        rows = self._rows(
            f"SELECT {_STEP_COLUMNS} FROM work_steps WHERE work_order_id = ? ORDER BY ordinal",
            (work_order_id,),
        )
        return [_to_step(row) for row in rows]

    def get(self, step_id: str) -> WorkStep:
        row = self._row(f"SELECT {_STEP_COLUMNS} FROM work_steps WHERE id = ?", (step_id,))
        if row is None:
            raise NotFoundError("no step with that id", step=step_id)
        return _to_step(row)

    def remove(self, step_id: str, *, actor: str) -> WorkStep:
        """Take a step off a job, because it was written against the wrong one."""
        actor = require_actor(actor)
        step = self.get(step_id)
        if step.done:
            raise ConflictError(
                "that step was already done, so it stays on the record", step=step_id
            )
        self._connection.execute("DELETE FROM work_steps WHERE id = ?", (step_id,))
        self.audit(
            "work.step_removed",
            "work_order",
            step.work_order_id,
            {"step": step_id, "body": step.body},
            actor=actor,
        )
        return step

    def done(self, step_id: str, *, on: date, actor: str) -> WorkStep:
        """Tick a step off, on the day it was actually done."""
        actor = require_actor(actor)
        step = self.get(step_id)
        if step.done:
            raise ConflictError("that step was already done", step=step_id)
        if on > self._clock.today():
            raise ValidationError("a step cannot be done on a day that has not come", given=on)
        update_row(
            self._connection, "work_steps", key={"id": step_id}, values={"done_on": on.isoformat()}
        )
        self.audit(
            "work.step_done", "work_order", step.work_order_id, {"on": on.isoformat()}, actor=actor
        )
        return self.get(step_id)
