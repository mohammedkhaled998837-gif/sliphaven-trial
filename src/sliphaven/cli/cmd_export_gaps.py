"""The empty days per berth, as the sheet the dock walks."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("gaps")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def gaps_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    destination: str,
) -> None:
    """Write the empty days of every berth, with what they would have earned.

    The dock walks this list in the low season, so the sheet carries the berth, the holes and the
    money in one row.
    """
    from sliphaven.domain.reports.gaps import build_gap_report

    period = period_from_options(month, start, end)
    found = build_gap_report(context.connection, context.clock, period)
    written = write_csv(
        Path(destination),
        ["dock", "berth", "empty_days", "open_days", "gaps", "closed_share", "lost"],
        [
            [
                row.dock_code,
                row.berth_code,
                str(row.gap_days),
                str(row.open_days),
                str(row.gaps),
                str(row.closed_share),
                str(row.gap_days * found.daily_rate.cents / 100),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "gap_days": found.gap_days,
            "lost_cents": found.lost.cents,
        },
        f"{written} berth(s) written to {destination}",
    )
