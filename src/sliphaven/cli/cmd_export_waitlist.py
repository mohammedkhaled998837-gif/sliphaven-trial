"""Demand for berths as the sheet the office prices from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam


@export.command("waitlist")
@click.option("--on", default=None, type=DateParam(), help="The day to read demand on.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def waitlist_export(context: AppContext, on: date | None, destination: str) -> None:
    """Write demand per berth class beside the berths that class can still sell.

    A waiting list on its own says nothing: nine boats waiting means one thing with nine berths
    free and another with none, so the sheet carries both.
    """
    from sliphaven.domain.reports.waitlist import build_waitlist_report

    day = on if on is not None else context.clock.today()
    found = build_waitlist_report(context.connection, context.clock, day, context.fit_policy)
    written = write_csv(
        Path(destination),
        ["class", "waiting", "offered", "longest_wait_days", "free_berths", "pressure"],
        [
            [
                row.berth_class.value,
                str(row.waiting),
                str(row.offered),
                str(row.longest_wait_days),
                str(row.free_berths),
                "" if row.pressure is None else str(row.pressure),
            ]
            for row in found.by_class
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "on": day.isoformat(),
            "waiting": found.waiting,
            "offered": found.offered,
        },
        f"{written} class(es) of demand written to {destination}",
    )
