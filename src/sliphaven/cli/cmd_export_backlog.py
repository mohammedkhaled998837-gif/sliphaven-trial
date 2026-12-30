"""The open work orders as the sheet the yard works from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam


@export.command("backlog")
@click.option("--on", default=None, type=DateParam(), help="The day to read the backlog on.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def backlog_export(context: AppContext, on: date | None, destination: str) -> None:
    """Write the open work orders with their age, their lateness and their estimate.

    The yard works this list on paper, so it carries the site, the contractor and the money in the
    same row as the job.
    """
    from sliphaven.domain.reports.backlog import build_backlog

    day = on if on is not None else context.clock.today()
    found = build_backlog(context.connection, on=day)
    written = write_csv(
        Path(destination),
        ["where", "job", "contractor", "opened", "due", "days_open", "days_late", "estimate"],
        [
            [
                row.where,
                row.summary,
                row.contractor,
                row.opened_on.isoformat(),
                row.due_on.isoformat() if row.due_on is not None else "",
                str(row.age_days(day)),
                str(row.late_days(day)),
                str(row.estimate),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "on": day.isoformat(),
            "late_count": len(found.late),
            "committed_cents": found.committed.cents,
        },
        f"{written} open job(s) written to {destination}",
    )
