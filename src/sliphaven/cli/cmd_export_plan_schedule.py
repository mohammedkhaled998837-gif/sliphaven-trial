"""A payment plan's schedule as the sheet the office sends an owner."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.errors import NotFoundError


@export.command("plan-schedule")
@click.argument("invoice_id")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def plan_schedule_export(
    context: AppContext, invoice_id: str, on_day: date | None, destination: str
) -> None:
    """Write the instalments of an invoice's payment plan, with what is met and what is still due.

    An owner asking what they owe and when wants the schedule rather than a balance, so the sheet
    carries the day, the amount, whether it was met and what is left after each instalment.
    """
    from sliphaven.domain.instalments import plan_for, schedule_for
    from sliphaven.store.repositories import resolve

    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    on = on_day or context.clock.today()
    view = plan_for(context.connection, context.clock, invoice.id, on=on)
    if view is None:
        raise NotFoundError("that invoice has no plan in force", invoice=invoice.number)
    rows = schedule_for(view)
    written = write_csv(
        Path(destination),
        ["ordinal", "due_on", "amount", "met", "still_due", "cumulative"],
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
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "invoice": invoice.number,
            "on": on.isoformat(),
            "behind": view.behind,
        },
        f"{written} instalment(s) of {invoice.number} written to {destination}",
    )
