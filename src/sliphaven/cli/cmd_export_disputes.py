"""Queried invoices as the sheet the office answers from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("disputes")
@period_options
@click.option("--open-only", is_flag=True, help="Only the queries nobody has answered yet.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def disputes_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    open_only: bool,
    destination: str,
) -> None:
    """Write the queried invoices with the reason, the day it was raised and what is owed.

    A query stops the late fee and the reminders, so this is the list of money sitting still. The
    sheet carries the reason in the owner's words, because the answer starts there.
    """
    from sliphaven.domain.reports.disputes import build_dispute_report

    period = period_from_options(month, start, end)
    found = build_dispute_report(context.connection, period)
    rows = [row for row in found.rows if row.lifted_on is None] if open_only else list(found.rows)
    written = write_csv(
        Path(destination),
        ["invoice", "owner", "raised", "lifted", "days_open", "outstanding", "reason"],
        [
            [
                row.invoice_number,
                row.owner_name,
                row.raised_on.isoformat(),
                row.lifted_on.isoformat() if row.lifted_on is not None else "",
                str(row.days_open(period.end)),
                str(row.outstanding),
                row.reason,
            ]
            for row in rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "open_only": open_only,
            "outstanding_cents": sum(row.outstanding.cents for row in rows),
        },
        f"{written} queried invoice(s) written to {destination}",
    )
