"""The closing checklist as a sheet the office works through before the season ends."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.season_close import build_season_close


@export.command("season-close")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--days", default=120, show_default=True, type=click.IntRange(1, 200))
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def season_close_export(
    context: AppContext, as_of: date | None, days: int, destination: str
) -> None:
    """Write every contract ending in the window with the blockers on it.

    The sheet the office ticks through as the season ends: who is closing, what they still owe, what
    is held against them, and whether the boat is insured to the last day.
    """
    today = as_of or context.clock.today()
    found = build_season_close(context.connection, on=today, window_days=days)
    rows = [
        [
            row.ends_on.isoformat(),
            row.owner_name,
            row.berth_code,
            str(row.balance),
            str(row.deposit),
            row.insured_until.isoformat() if row.insured_until else "",
            "; ".join(row.blockers),
            "yes" if row.ready else "no",
            row.contract_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "ends_on",
            "owner",
            "berth",
            "balance",
            "deposit",
            "insured_until",
            "blockers",
            "ready",
            "id",
        ],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "contracts": len(rows),
            "ready": len(found.ready),
            "blocked": len(found.blocked),
            "owed_cents": found.owed.cents,
            "held_cents": found.held.cents,
        },
        f"{len(rows)} contract(s) written to {path}; {len(found.blocked)} blocked",
    )
