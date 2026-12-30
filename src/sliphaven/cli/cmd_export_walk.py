"""The sheet for the next walk: every berth that needs one, ready to be typed on."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.coverage import DEFAULT_INTERVAL_DAYS, build_coverage_report

#: The columns ``berth inspect-sheet`` reads back, so the sheet goes out and comes in on one format.
SHEET_COLUMNS = ("berth", "severity", "summary")


@export.command("walk-sheet")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.option(
    "--days",
    "interval",
    default=DEFAULT_INTERVAL_DAYS,
    show_default=True,
    type=click.IntRange(min=1),
    help="Which berths to put on the sheet: the ones past this many days.",
)
@click.option("--all", "every", is_flag=True, help="Every berth, walked recently or not.")
@click.option("--dock", "dock_ref", default=None, help="Only one pontoon, by code or id.")
@click.pass_obj
def walk_sheet_export(
    context: AppContext, destination: str, interval: int, every: bool, dock_ref: str | None
) -> None:
    """Write the berths that need a walk, in the format the walk comes back in.

    The sheet goes out with the berth column filled and the other two empty: the person on the
    pontoon writes the severity and what is wrong, and the same file goes back through
    ``berth inspect-sheet``. Nothing is retyped and no berth is left off because somebody could not
    remember which ones the last walk skipped.
    """
    found = build_coverage_report(
        context.connection, context.clock, interval=interval, dock_ref=dock_ref
    )
    chosen = (
        found.rows
        if every
        else tuple(
            row for row in found.rows if row.days_since is None or row.days_since >= interval
        )
    )
    rows = [[row.berth_code, "", ""] for row in chosen]
    path = Path(destination)
    write_csv(path, list(SHEET_COLUMNS), rows)
    context.emit(
        {
            "path": str(path),
            "berths": len(rows),
            "interval_days": interval,
            "never_walked": sum(1 for row in chosen if row.days_since is None),
            "berths_on_sheet": [row.berth_code for row in chosen],
        },
        f"{len(rows)} berth(s) written to {path} for a walk within {interval} day(s)",
    )
