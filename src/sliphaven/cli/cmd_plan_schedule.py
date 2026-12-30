"""A payment plan laid out instalment by instalment, as the owner would read it."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.instalments import plan_for, schedule_for
from sliphaven.errors import NotFoundError
from sliphaven.money import Money
from sliphaven.store.repositories import resolve


@report.command("plan-schedule")
@click.argument("invoice_id")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def plan_schedule(context: AppContext, invoice_id: str, on_day: date | None) -> None:
    """The schedule on an invoice: when each instalment falls due and whether it is met.

    An owner asking what they still owe and when wants the schedule rather than a balance. The
    money received is applied to the earliest instalments first, which is what the office would
    say out loud.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    on = on_day or context.clock.today()
    view = plan_for(context.connection, context.clock, invoice.id, on=on)
    if view is None:
        raise NotFoundError("that invoice has no plan in force", invoice=invoice.number)
    rows = schedule_for(view)
    body = table(
        ["#", "due", "amount", "met", "still due", "cumulative"],
        [
            [
                str(row.ordinal),
                row.due_on.isoformat(),
                str(row.amount),
                str(row.met),
                str(row.outstanding),
                str(row.cumulative),
            ]
            for row in rows
        ],
    )
    scheduled = Money.sum(row.amount for row in rows)
    footer = (
        f"{invoice.number}: {view.paid} received of {scheduled} scheduled; {view.behind} behind"
    )
    context.emit(
        {
            "invoice": invoice.number,
            "on": on.isoformat(),
            "instalments": [
                {
                    "ordinal": row.ordinal,
                    "due_on": row.due_on.isoformat(),
                    "amount_cents": row.amount.cents,
                    "met_cents": row.met.cents,
                    "outstanding_cents": row.outstanding.cents,
                    "cumulative_cents": row.cumulative.cents,
                }
                for row in rows
            ],
            "scheduled_cents": Money.sum(row.amount for row in rows).cents,
            "paid_cents": view.paid.cents,
            "behind_cents": view.behind.cents,
            "next_due": view.next_due.due_on.isoformat() if view.next_due else None,
        },
        body + "\n" + footer,
    )
