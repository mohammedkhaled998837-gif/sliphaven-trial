"""The boat list as a sheet: what the yard has on its books and whose it is."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository


@export.command("vessels")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def vessels_export(context: AppContext, destination: str) -> None:
    """Write every boat on file with its dimensions and the owner it belongs to.

    The surveyor asks for it, the insurance broker asks for it, and the yard asks for it every time
    a berth has to be re-let: the list of boats with a length, a beam and a name on the owner.
    """
    owners = {
        owner.id: owner.name
        for owner in OwnerRepository(context.connection, context.clock).list_all()
    }
    records = VesselRepository(context.connection, context.clock).list_all()
    rows = [
        [
            vessel.registration,
            vessel.name,
            owners.get(vessel.owner_id, ""),
            vessel.vessel_type.value,
            f"{vessel.loa_mm / 1000:.2f}",
            f"{vessel.beam_mm / 1000:.2f}",
            f"{vessel.draft_mm / 1000:.2f}",
            vessel.id,
        ]
        for vessel in records
    ]
    path = Path(destination)
    write_csv(
        path,
        ["registration", "name", "owner", "type", "loa_m", "beam_m", "draft_m", "id"],
        rows,
    )
    context.emit(
        {"path": str(path), "vessels": len(rows)},
        f"{len(rows)} vessel(s) written to {path}",
    )
