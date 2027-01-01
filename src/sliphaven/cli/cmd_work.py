"""Dockside work: what is being fixed, who is doing it, and what it cost."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, listing, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.maintenance import close_work_order, open_work_order
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import WorkOrder, WorkStep
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.work_orders import WorkOrderRepository, WorkStepRepository


@click.group()
def work() -> None:
    """Track jobs on the docks and what they cost."""


def register(root: click.Group) -> None:
    root.add_command(work)


def _payload(order: WorkOrder) -> dict[str, object]:
    return {
        "id": order.id,
        "summary": order.summary,
        "status": order.status.value,
        "berth": order.berth_id,
        "dock": order.dock_id,
        "contractor": order.contractor,
        "opened_on": order.opened_on.isoformat(),
        "due_on": order.due_on.isoformat() if order.due_on else None,
        "completed_on": order.completed_on.isoformat() if order.completed_on else None,
        "cost_cents": order.cost.cents,
        "estimate_cents": order.estimate.cents,
        "billed_cents": order.billed.cents,
        "billed_on": order.billed_on.isoformat() if order.billed_on else None,
        "invoice_id": order.invoice_id,
        "closure": order.closure_id,
    }


@work.command("add")
@click.argument("summary")
@click.option("--berth", "berth_id", default=None, help="The berth the job is on.")
@click.option("--dock", "dock_id", default=None, help="The dock, for work between berths.")
@click.option("--contractor", default=None, help="Who is doing the work.")
@click.option("--opened", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--due", default=None, type=DateParam(), help="When it should be finished.")
@click.option(
    "--estimate",
    "estimate",
    default=None,
    type=MoneyParam(),
    help="What the job is expected to cost, before it is done.",
)
@click.option("--close-from", default=None, type=DateParam(), help="First day out of service.")
@click.option("--close-to", default=None, type=DateParam(), help="Day the berth reopens.")
@click.pass_obj
def add(
    context: AppContext,
    summary: str,
    berth_id: str | None,
    dock_id: str | None,
    contractor: str | None,
    opened: date | None,
    due: date | None,
    close_from: date | None,
    close_to: date | None,
    estimate: Money | None,
) -> None:
    """Record a job on a berth or a dock."""
    closed_for = None
    if close_from is not None or close_to is not None:
        if close_from is None or close_to is None:
            raise click.UsageError("--close-from and --close-to go together")
        closed_for = DateRange(close_from, close_to)
    berth_id, dock_id = resolve.place(context.connection, context.clock, berth_id, dock_id)
    order = open_work_order(
        context.connection,
        context.clock,
        summary=summary,
        opened_on=opened or context.clock.today(),
        actor=context.actor,
        berth_id=berth_id,
        dock_id=dock_id,
        contractor=contractor,
        due_on=due,
        closed_for=closed_for,
        estimate=estimate,
    )
    context.emit(
        _payload(order),
        f"work order {order.id} open: {order.summary}"
        + (f" (berth closed from {closed_for})" if closed_for else ""),
    )


@work.command("list")
@click.option("--open", "open_only", is_flag=True, help="Only the jobs still running.")
@click.option("--overdue", "overdue_only", is_flag=True, help="Only jobs past their due date.")
@click.option("--berth", "berth_id", default=None)
@click.option("--dock", "dock_id", default=None)
@click.pass_obj
def list_orders(
    context: AppContext,
    open_only: bool,
    overdue_only: bool,
    berth_id: str | None,
    dock_id: str | None,
) -> None:
    """Every job on file, oldest first."""
    berth_id, dock_id = resolve.place(context.connection, context.clock, berth_id, dock_id)
    orders = WorkOrderRepository(context.connection, context.clock).list_all(
        status=WorkOrderStatus.OPEN if open_only else None,
        berth_id=berth_id,
        dock_id=dock_id,
    )
    if overdue_only:
        today = context.clock.today()
        orders = [order for order in orders if order.overdue_on(today)]
    berths = {
        berth.id: berth.code
        for berth in BerthRepository(context.connection, context.clock).list_all()
    }
    docks = {
        dock.id: dock.code for dock in DockRepository(context.connection, context.clock).list_all()
    }
    body = listing(
        ["id", "opened", "status", "where", "summary", "cost", "billed"],
        [
            [
                order.id,
                order.opened_on.isoformat(),
                order.status.value,
                berths.get(order.berth_id or "") or docks.get(order.dock_id or "") or "marina",
                order.summary,
                str(order.cost),
                str(order.billed) if order.was_billed else "",
            ]
            for order in orders
        ],
        "no work orders on file",
    )
    context.emit({"count": len(orders), "orders": [_payload(order) for order in orders]}, body)


@work.command("done")
@click.argument("work_id")
@click.option("--on", "completed_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--cost", default=None, type=MoneyParam(), help="What the job cost the marina.")
@click.option(
    "--anyway",
    is_flag=True,
    help="Close it even though steps on it are still open.",
)
@click.pass_obj
def done(
    context: AppContext,
    work_id: str,
    completed_on: date | None,
    cost: Money | None,
    anyway: bool,
) -> None:
    """Finish a job and record its cost.

    A job with steps nobody has ticked is refused, because closing it is how the painting is
    discovered in the spring by the owner rather than in the week by the yard. `--anyway` closes it
    when the step list was wrong rather than the work unfinished.
    """
    order = close_work_order(
        context.connection,
        context.clock,
        work_id,
        actor=context.actor,
        status=WorkOrderStatus.DONE,
        completed_on=completed_on or context.clock.today(),
        cost=cost,
        anyway=anyway,
    )
    context.emit(_payload(order), f"work order {order.id} done, cost {order.cost}")


@work.command("bill")
@click.argument("work_id")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number to charge.")
@click.option("--reason", required=True, help="The line the owner reads on the bill.")
@click.option(
    "--markup",
    default="0",
    show_default=True,
    help="Percent the marina adds on top of what the job cost.",
)
@click.option("--amount", default=None, type=MoneyParam(), help="Charge this instead of the cost.")
@click.option("--on", "billed_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def bill(
    context: AppContext,
    work_id: str,
    invoice_id: str,
    reason: str,
    markup: str,
    amount: Money | None,
    billed_on: date | None,
) -> None:
    """Put a finished job's cost on an owner's invoice, once.

    A repair on a berth is the marina's money until somebody bills it, so the job carries the
    invoice it reached and the figure it was charged at. The margin is the marina's own: the cost,
    or the cost with a percentage on top, or a figure given outright.
    """
    from decimal import Decimal, InvalidOperation

    from sliphaven.domain.work_billing import bill_work
    from sliphaven.errors import ValidationError

    try:
        percent = Decimal(markup)
    except InvalidOperation as wrong:
        raise ValidationError("a margin has to be a number", given=markup) from wrong
    billed = bill_work(
        context.connection,
        context.clock,
        work_id,
        invoice_id=invoice_id,
        reason=reason,
        on=billed_on or context.clock.today(),
        actor=context.require_actor(),
        markup_percent=percent,
        amount=amount,
    )
    context.emit(
        {
            "work_order": billed.work.id,
            "invoice": billed.invoice_number,
            "charged_cents": billed.charged.cents,
            "cost_cents": billed.work.cost.cents,
            "margin_cents": billed.margin.cents,
            "billed_on": billed.work.billed_on.isoformat() if billed.work.billed_on else None,
            "reason": billed.work.bill_reason,
        },
        f"work order {billed.work.id} billed at {billed.charged} on {billed.invoice_number}",
    )


@work.command("cancel")
@click.argument("work_id")
@click.pass_obj
def cancel(context: AppContext, work_id: str) -> None:
    """Call a job off; any closure it opened is lifted."""
    order = close_work_order(
        context.connection,
        context.clock,
        work_id,
        actor=context.actor,
        status=WorkOrderStatus.CANCELLED,
    )
    context.emit(_payload(order), f"work order {order.id} cancelled")


@work.command("assign")
@click.argument("work_id")
@click.argument("contractor", required=False)
@click.option("--due", "due_on", default=None, type=DateParam(), help="The day it is promised for.")
@click.pass_obj
def assign(context: AppContext, work_id: str, contractor: str | None, due_on: date | None) -> None:
    """Name the contractor on an open job, or take the name back off.

    An open job with nobody against it waits for whoever walks past. Naming the contractor puts a
    name on the sheet, and a promised day gives the office something to chase instead of watching
    the job age in the list. With no name given, the job goes back to unassigned.
    """
    record = WorkOrderRepository(context.connection, context.clock).assign(
        work_id, contractor, due_on=due_on, actor=context.require_actor()
    )
    where = "unassigned" if record.contractor is None else record.contractor
    promised = f", promised for {record.due_on.isoformat()}" if record.due_on else ""
    context.emit(
        _payload(record),
        f"{record.id} {where}{promised}",
    )


@work.command("reopen")
@click.argument("work_id")
@click.option("--reason", required=True, help="Why the job is open again.")
@click.pass_obj
def reopen(context: AppContext, work_id: str, reason: str) -> None:
    """Put a closed job back on the open list, because it was not done after all.

    A job closed by mistake, or closed as done and found still leaking the next morning. The cost
    already recorded stays as the cost so far and the reason says why it is open again, so the sheet
    reads closed, reopened with a reason, rather than the job quietly appearing twice.
    """
    record = WorkOrderRepository(context.connection, context.clock).reopen(
        work_id, reason=reason, actor=context.require_actor()
    )
    context.emit(_payload(record), f"{record.id} open again: {reason.strip()}")


@work.command("promise")
@click.argument("work_id")
@click.option("--due", "due_on", required=True, type=DateParam(), help="The new promised day.")
@click.pass_obj
def promise(context: AppContext, work_id: str, due_on: date) -> None:
    """Move the day a job is promised for, without touching who is doing it.

    The contractor rings to say Thursday is not going to happen. Reassigning the job to move the
    date would take their name off it and leave nobody on the sheet, which is how a job gets lost
    between two people who both thought the other had it.
    """
    record = WorkOrderRepository(context.connection, context.clock).promise(
        work_id, due_on, actor=context.require_actor()
    )
    who = record.contractor or "nobody yet"
    context.emit(_payload(record), f"{record.id} promised for {due_on.isoformat()} ({who})")


def _step_payload(step: WorkStep) -> dict[str, object]:
    return {
        "id": step.id,
        "work_order": step.work_order_id,
        "ordinal": step.ordinal,
        "body": step.body,
        "done_on": None if step.done_on is None else step.done_on.isoformat(),
        "done": step.done,
    }


@work.group("step")
def step() -> None:
    """The steps a job is worked through, so the painting is not left out of the job."""


@step.command("add")
@click.argument("work_id")
@click.argument("body")
@click.pass_obj
def step_add(context: AppContext, work_id: str, body: str) -> None:
    """Put the next step on a job, numbered after the ones already there.

    A pontoon job is not one thing: lift the boat, weld the bracket, paint it, put the boat back.
    The office writes the job down as a sentence and the contractor works through the steps in their
    head, which is how a job is called finished with the painting not done.
    """
    order = WorkOrderRepository(context.connection, context.clock).get(work_id)
    written = WorkStepRepository(context.connection, context.clock).add(
        order.id, body, actor=context.require_actor()
    )
    context.emit(
        _step_payload(written),
        f"step {written.ordinal} on job {order.id}: {written.body}",
    )


@step.command("list")
@click.argument("work_id")
@click.pass_obj
def step_list(context: AppContext, work_id: str) -> None:
    """Every step of one job, in the order it is worked through."""
    order = WorkOrderRepository(context.connection, context.clock).get(work_id)
    steps = WorkStepRepository(context.connection, context.clock).for_order(order.id)
    body = (
        table(
            ["step", "done", "what"],
            [
                [
                    str(item.ordinal),
                    item.done_on.isoformat() if item.done_on else "-",
                    item.body,
                ]
                for item in steps
            ],
        )
        + f"\n{len(steps)} step(s) on job {order.id},"
        f" {sum(1 for item in steps if item.done)} done"
        if steps
        else f"job {order.id} has no steps on it"
    )
    context.emit(
        {
            "work_order": order.id,
            "count": len(steps),
            "done": sum(1 for item in steps if item.done),
            "steps": [_step_payload(item) for item in steps],
        },
        body,
    )


@step.command("remove")
@click.argument("step_id")
@click.pass_obj
def step_remove(context: AppContext, step_id: str) -> None:
    """Take a step off a job, because it was written against the wrong one.

    A step that has been ticked stays on the record: the work happened, and a list that forgets it
    is a list the office cannot use to say what was done.
    """
    gone = WorkStepRepository(context.connection, context.clock).remove(
        step_id, actor=context.require_actor()
    )
    context.emit(
        {**_step_payload(gone), "removed": True},
        f"step {gone.ordinal} taken off job {gone.work_order_id}",
    )


@step.command("done")
@click.argument("step_id")
@click.option("--on", "done_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def step_done(context: AppContext, step_id: str, done_on: date | None) -> None:
    """Tick a step off, on the day it was actually done."""
    finished = WorkStepRepository(context.connection, context.clock).done(
        step_id, on=done_on or context.clock.today(), actor=context.require_actor()
    )
    context.emit(
        _step_payload(finished),
        f"step {finished.ordinal} of job {finished.work_order_id} done on {finished.done_on}",
    )
