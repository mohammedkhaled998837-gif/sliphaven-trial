"""The transient book as a sheet: every stay, its boat and what it came to."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.stays import StayRepository
from sliphaven.store.repositories.vessels import VesselRepository


@export.command("stays")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def stays_export(context: AppContext, destination: str) -> None:
    """Write every transient stay with its boat, owner, berth and nights.

    The transient book is what the office reads back when a guest asks what they were charged for,
    and what the yard counts when it works out how much of the season was visitors rather than
    contracts.
    """
    owners = {
        item.id: item.name for item in OwnerRepository(context.connection, context.clock).list_all()
    }
    vessels = {
        item.id: item.name
        for item in VesselRepository(context.connection, context.clock).list_all()
    }
    berths = {
        item.id: item.code for item in BerthRepository(context.connection, context.clock).list_all()
    }
    rows = [
        [
            stay.period.start.isoformat(),
            stay.period.end.isoformat(),
            str(stay.period.nights),
            vessels.get(stay.vessel_id, ""),
            owners.get(stay.owner_id, ""),
            berths.get(stay.berth_id or "", ""),
            stay.status.value,
            "yes" if stay.liveaboard else "no",
            stay.id,
        ]
        for stay in StayRepository(context.connection, context.clock).list_all()
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "arrival",
            "departure",
            "nights",
            "vessel",
            "owner",
            "berth",
            "status",
            "liveaboard",
            "id",
        ],
        rows,
    )
    context.emit(
        {"path": str(path), "stays": len(rows)},
        f"{len(rows)} stay(s) written to {path}",
    )
