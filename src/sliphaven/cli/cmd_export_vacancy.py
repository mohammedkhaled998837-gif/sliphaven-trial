"""The berths coming free, as the sheet the office fills them from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam


@export.command("vacancy")
@click.option("--on", default=None, type=DateParam(), help="The day to read it on.")
@click.option(
    "--days",
    default=30,
    show_default=True,
    type=click.IntRange(1, 365),
    help="How far ahead to look for berths coming free.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def vacancy_export(context: AppContext, on: date | None, days: int, destination: str) -> None:
    """Write the berths free today and the ones coming free inside the window.

    The office calls from this sheet, so the berth, the boat leaving, the day it leaves and what
    filling it is worth all sit in one row.
    """
    from sliphaven.cli.cmd_report_vacancy import default_rate
    from sliphaven.domain.reports.vacancy import build_vacancy_report

    day = on if on is not None else context.clock.today()
    found = build_vacancy_report(
        context.connection, context.clock, on=day, days=days, daily_rate=default_rate(context, day)
    )
    written = write_csv(
        Path(destination),
        ["dock", "berth", "free_on", "held_by", "free_days", "worth"],
        [
            [
                row.dock_code,
                row.berth_code,
                row.free_on.isoformat() if row.free_on is not None else "",
                row.held_by,
                str(row.free_days),
                str(row.worth),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "on": day.isoformat(),
            "days": days,
            "free_today": len(found.free_today),
            "worth_cents": found.worth.cents,
        },
        f"{written} berth(s) written to {destination}",
    )
