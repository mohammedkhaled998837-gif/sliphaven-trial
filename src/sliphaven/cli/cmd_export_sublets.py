"""The sublet sheet: every berth lent to a guest, and what the yard is owed for it."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.sublets import build_sublet_report


@export.command("sublets")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def sublets_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the berths lent to guests in a window, with the share on each line."""
    found = build_sublet_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.sublet.period.start.isoformat(),
            row.sublet.period.end.isoformat(),
            row.berth_code,
            row.owner_name,
            row.sublet.guest,
            row.sublet.contact or "",
            str(row.sublet.nights),
            str(row.sublet.nightly),
            str(row.sublet.worth),
            str(row.sublet.share_bps),
            str(row.sublet.share),
            "" if row.sublet.cancelled_on is None else row.sublet.cancelled_on.isoformat(),
            row.sublet.id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "from",
            "to",
            "berth",
            "holder",
            "guest",
            "contact",
            "nights",
            "nightly",
            "worth",
            "share_bps",
            "share",
            "cancelled_on",
            "id",
        ],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "sublets": len(rows),
            "worth_cents": found.worth.cents,
            "share_cents": found.share.cents,
        },
        f"{len(rows)} sublet(s) written to {path}; {found.share} of it the yard's",
    )
