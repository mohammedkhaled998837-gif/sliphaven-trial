"""The schedule agreed with an owner who cannot pay in one go."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.params import EventDay
from sliphaven.cli.plan_view import schedule_payload, schedule_table
from sliphaven.domain.instalments import agree_plan, cancel_plan, plan_for, revise_plan
from sliphaven.store.repositories import resolve


@click.group()
def plan() -> None:
    """Agree a payment plan on an invoice, and read it back."""


def register(root: click.Group) -> None:
    """Attach the plan commands to the payment group."""
    group = root.commands.get("payment")
    if not isinstance(group, click.Group):
        raise RuntimeError("the payment group has to be registered before its plans")
    group.add_command(plan)


@plan.command("create")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--instalments", required=True, type=click.IntRange(2, 12))
@click.option("--every-days", default=30, show_default=True, type=click.IntRange(1, 90))
@click.option("--reason", required=True, help="What the owner said, in a line.")
@click.option("--on", "agreed_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def create_plan(
    context: AppContext,
    invoice_id: str,
    instalments: int,
    every_days: int,
    reason: str,
    agreed_on: date | None,
) -> None:
    """Split an invoice's balance into dated parts and write the schedule down.

    The parts add up to the balance exactly, with the cents left over on the last
    one, so nobody pays a rounding difference. What was agreed is stored as rows, not
    re-derived later: a bill that moves afterwards does not move the schedule.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    view = agree_plan(
        context.connection,
        context.clock,
        invoice.id,
        instalments=instalments,
        every_days=every_days,
        reason=reason,
        on=agreed_on or context.clock.today(),
        actor=context.require_actor(),
    )
    body = table(
        ["instalment", "due", "amount"],
        [
            [str(item.ordinal), item.due_on.isoformat(), str(item.amount)]
            for item in view.instalments
        ],
    )
    context.emit(
        {
            "invoice": view.invoice.number,
            "instalments": [
                {
                    "ordinal": item.ordinal,
                    "due_on": item.due_on.isoformat(),
                    "amount_cents": item.amount.cents,
                }
                for item in view.instalments
            ],
            "total_cents": sum(item.amount.cents for item in view.instalments),
            "reason": view.plan.reason,
        },
        body
        + f"\n{instalments} instalment(s) on {view.invoice.number}, agreed {view.plan.agreed_on}",
    )


@plan.command("show")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for a past day.")
@click.pass_obj
def show_plan(context: AppContext, invoice_id: str, on_day: date | None) -> None:
    """How the schedule stands: what is due, what is behind, and what is next."""
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    on = on_day or context.clock.today()
    view = plan_for(context.connection, context.clock, invoice.id, on=on)
    if view is None:
        raise click.ClickException(f"{invoice.number} has no payment plan")
    body = table(
        ["instalment", "due", "amount", "met"],
        [
            [
                str(item.ordinal),
                item.due_on.isoformat(),
                str(item.amount),
                "yes" if item.due_on <= on and view.paid.cents >= item.amount.cents else "",
            ]
            for item in view.instalments
        ],
    )
    following = view.next_due
    footer = f"{invoice.number}: {view.paid} paid, {view.due_by_now} due by {on}, " + (
        "on track" if view.on_track else f"{view.behind} behind"
    )
    if following is not None:
        footer += f"; next {following.amount} on {following.due_on}"
    context.emit(
        {
            **schedule_payload(view),
            "on": on.isoformat(),
            "paid_cents": view.paid.cents,
            "due_cents": view.due_by_now.cents,
            "behind_cents": view.behind.cents,
            "on_track": view.on_track,
            "next_due": None
            if following is None
            else {
                "ordinal": following.ordinal,
                "due_on": following.due_on.isoformat(),
                "amount_cents": following.amount.cents,
            },
        },
        body + "\n" + footer,
    )


@plan.command("revise")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--instalments", required=True, type=click.IntRange(2, 12))
@click.option("--every-days", default=30, show_default=True, type=click.IntRange(1, 90))
@click.option("--reason", required=True, help="Why the arrangement is being stretched.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def revise(
    context: AppContext,
    invoice_id: str,
    instalments: int,
    every_days: int,
    reason: str,
    on_day: date | None,
) -> None:
    """Agree a new schedule from what is still owed, keeping the old one on file.

    The old schedule is called off rather than edited, so the record can still answer
    what was agreed before; the new plan splits the balance that is left, so a payment
    already made is not asked for twice.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    view = revise_plan(
        context.connection,
        context.clock,
        invoice.id,
        instalments=instalments,
        every_days=every_days,
        reason=reason,
        on=on_day or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        schedule_payload(view),
        schedule_table(view)
        + f"\nreplaced the plan on {view.invoice.number} with {instalments} part(s)",
    )


@plan.command("cancel")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--reason", required=True, help="Why the arrangement is being called off.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def cancel(context: AppContext, invoice_id: str, reason: str, on_day: date | None) -> None:
    """Call a plan off, keeping the schedule and the reason on file.

    The days already agreed stay in the record: a plan that vanishes leaves the office
    unable to say what was arranged when the debt is questioned later. What changes is
    that the arrangement stops holding the late fee back.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    on = on_day or context.clock.today()
    cancelled = cancel_plan(
        context.connection,
        context.clock,
        invoice.id,
        reason=reason,
        on=on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": invoice.number,
            "cancelled_on": on.isoformat(),
            "reason": cancelled.cancel_reason,
            "instalments": cancelled.instalments,
        },
        f"the plan on {invoice.number} was called off on {on}: {cancelled.cancel_reason}",
    )
