"""The aged debt sheet as a file the office can hand to a partner or a lender."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.statement import aged_dock_balances, aged_owner_balances
from sliphaven.periods import month_bounds, parse_month


@export.command("aged")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option(
    "--by",
    "split",
    default="owner",
    show_default=True,
    type=click.Choice(["owner", "dock"]),
    help="Split the sheet by owner or by dock.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def aged_export(context: AppContext, month: str | None, split: str, destination: str) -> None:
    """Write the aged debt sheet: one row per owner or dock, the 30/60/90 buckets and the total."""
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    buckets = ("0-30", "31-60", "61-90", "90+")
    if split == "dock":
        docks = aged_dock_balances(context.connection, context.clock, period)
        rows = [
            [row.dock_name, *(str(row.buckets[name]) for name in buckets), str(row.owed)]
            for row in docks
        ]
        label = "dock"
        owed = sum(row.owed.cents for row in docks)
    else:
        owners = aged_owner_balances(context.connection, context.clock, period)
        rows = [
            [row.owner_name, *(str(row.buckets[name]) for name in buckets), str(row.owed)]
            for row in owners
        ]
        label = "owner"
        owed = sum(row.owed.cents for row in owners)
    written = write_csv(Path(destination), [label, *buckets, "owed"], rows)
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "as_of": period.end.isoformat(),
            "split": split,
            "owed_cents": owed,
        },
        f"{written} {label}(s), {owed} owed at {period.end.isoformat()}, written to {destination}",
    )
