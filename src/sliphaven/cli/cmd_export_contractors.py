"""What each contractor was paid, as the sheet the office checks the invoices against."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("contractors")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def contractors_export(
    context: AppContext, month: str | None, start: date | None, end: date | None, destination: str
) -> None:
    """Write what each contractor was paid, beside what those jobs were estimated at.

    The office checks a contractor's invoice against this sheet, so the estimate has to be in the
    row: a job that came in over its quote is the whole reason to open the file.
    """
    from sliphaven.domain.maintenance import contractor_spend

    if month is None and start is None and end is None:
        today = context.clock.today()
        month = f"{today.year:04d}-{today.month:02d}"
    period = period_from_options(month, start, end)
    lines = contractor_spend(context.connection, period)
    written = write_csv(
        Path(destination),
        ["contractor", "jobs", "estimate", "cost", "over"],
        [
            [
                line.contractor,
                str(line.jobs),
                str(line.estimate),
                str(line.cost),
                str(line.over),
            ]
            for line in lines
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "cost_cents": sum(line.cost.cents for line in lines),
            "estimate_cents": sum(line.estimate.cents for line in lines),
        },
        f"{written} contractor(s) written to {destination}",
    )
