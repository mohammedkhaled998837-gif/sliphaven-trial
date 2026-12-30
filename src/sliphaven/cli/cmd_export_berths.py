"""The yard's berth list as a sheet: what is where, how big, and what it is doing."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository


@export.command("berths")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def berths_export(context: AppContext, destination: str) -> None:
    """Write every berth with its dock, class, dimensions, power post and status.

    The list the yard prints and walks with, and the one the broker is sent when a boat needs a
    berth the marina has not got: what exists, how big it is, and what is out of service.
    """
    docks = {
        item.id: item.code for item in DockRepository(context.connection, context.clock).list_all()
    }
    berths = BerthRepository(context.connection, context.clock).list_all()
    rows = [
        [
            docks.get(berth.dock_id, ""),
            berth.code,
            berth.berth_class.value,
            f"{berth.length_mm / 1000:.2f}",
            f"{berth.beam_mm / 1000:.2f}",
            f"{berth.depth_mm / 1000:.2f}",
            str(berth.power_amps),
            "yes" if berth.has_water else "no",
            berth.status.value,
            berth.id,
        ]
        for berth in berths
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "dock",
            "code",
            "class",
            "length_m",
            "beam_m",
            "depth_m",
            "power_amps",
            "water",
            "status",
            "id",
        ],
        rows,
    )
    in_service = sum(1 for berth in berths if berth.is_bookable)
    context.emit(
        {"path": str(path), "berths": len(rows), "in_service": in_service},
        f"{len(rows)} berth(s) written to {path}; {in_service} in service",
    )
