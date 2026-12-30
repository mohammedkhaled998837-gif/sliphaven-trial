"""Seasonal against transient money, as the sheet the office prices from."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext


@export.command("moorage-mix")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with that month.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def mix_export(context: AppContext, month: str | None, months: int, destination: str) -> None:
    """Write the seasonal and transient money of each month, with the transient share."""
    from sliphaven.domain.reports.moorage_mix import build_mix_report
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_mix_report(context.connection, months=months, ending=ending)
    written = write_csv(
        Path(destination),
        ["month", "seasonal", "transient", "total", "transient_share"],
        [
            [
                row.month,
                str(row.seasonal),
                str(row.transient),
                str(row.total),
                str(row.transient_share),
            ]
            for row in found.months
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "seasonal_cents": found.seasonal.cents,
            "transient_cents": found.transient.cents,
        },
        f"{written} month(s) written to {destination}",
    )
