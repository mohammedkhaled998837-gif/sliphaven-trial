"""The months already on the books, as the sheet a sales meeting works from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam


@export.command("capacity-forecast")
@click.option("--from", "starting", default=None, type=DateParam(), help="First month to cover.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months ahead to cover.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def forecast_export(
    context: AppContext, starting: date | None, months: int, destination: str
) -> None:
    """Write what each month ahead has sold and what the rest of it is worth."""
    from sliphaven.cli.cmd_report_vacancy import default_rate
    from sliphaven.domain.reports.capacity_forecast import build_forecast

    day = starting if starting is not None else context.clock.today()
    first = date(day.year, day.month, 1)
    found = build_forecast(
        context.connection,
        context.clock,
        starting=first,
        months=months,
        daily_rate=default_rate(context),
    )
    written = write_csv(
        Path(destination),
        ["month", "booked_days", "capacity_days", "free_days", "worth"],
        [
            [
                row.month,
                str(row.booked_days),
                str(row.capacity_days),
                str(row.free_days),
                str(row.worth),
            ]
            for row in found.months
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "booked_days": found.booked_days,
            "free_days": found.free_days,
            "worth_cents": found.worth.cents,
        },
        f"{written} month(s) written to {destination}",
    )
