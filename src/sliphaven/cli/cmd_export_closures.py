"""The works schedule as a sheet: which berth is closed, from when, and why."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.closures import build_closures_ahead
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.docks import DockRepository


@export.command("closures")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def closures_export(context: AppContext, destination: str) -> None:
    """Write every closure with the berth or dock it covers and the reason on it.

    The works schedule is what the yard plans the season around and what the office checks before it
    promises a berth: a closure nobody wrote down is a berth promised twice.
    """
    berths = {
        item.id: item.code for item in BerthRepository(context.connection, context.clock).list_all()
    }
    docks = {
        item.id: item.code for item in DockRepository(context.connection, context.clock).list_all()
    }
    closures = ClosureRepository(context.connection, context.clock).list_all()
    rows = [
        [
            "dock" if closure.dock_id else "berth",
            docks.get(closure.dock_id or "", "") or berths.get(closure.berth_id or "", ""),
            closure.period.start.isoformat(),
            closure.period.end.isoformat(),
            str(closure.period.days),
            closure.reason,
            closure.id,
        ]
        for closure in closures
    ]
    path = Path(destination)
    write_csv(path, ["covers", "code", "start", "end", "days", "reason", "id"], rows)
    context.emit(
        {"path": str(path), "closures": len(rows)},
        f"{len(rows)} closure(s) written to {path}",
    )


@export.command("closures-ahead")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def closures_ahead_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the closures starting in a window with the boats already booked onto them.

    The sheet for the works meeting: which pontoon shuts when, for how long, and who has to be
    moved off it. A closure with a boat on it is a phone call somebody has to make this week, and
    the sheet is how the office sees it while there is still time to ring.
    """
    found = build_closures_ahead(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.starts.isoformat(),
            row.closure.period.end.isoformat(),
            row.where,
            str(row.days),
            str(row.berths),
            str(row.booked),
            row.closure.reason,
            row.closure.id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        ["starts", "until", "where", "days", "berths", "booked", "reason", "id"],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "count": found.count,
            "days": found.days,
            "booked": found.booked,
        },
        f"{found.count} closure(s) written to {path}; {found.booked} booking(s) to move",
    )
