"""The season's contracts as a sheet: every berth, every boat, every tariff."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.vessels import VesselRepository


@export.command("contracts")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def contracts_export(context: AppContext, destination: str) -> None:
    """Write every contract on file with the owner, the boat, the berth and the tariff.

    The season's agreements in one sheet, which is what the yard takes to the pontoon to check who
    is where, and what the office sends the accountant at the end of it.
    """
    owners = {
        item.id: item.name for item in OwnerRepository(context.connection, context.clock).list_all()
    }
    vessels = {
        item.id: item.registration
        for item in VesselRepository(context.connection, context.clock).list_all()
    }
    berths = {
        item.id: item.code for item in BerthRepository(context.connection, context.clock).list_all()
    }
    plans = {
        item.id: item.code
        for item in RatePlanRepository(context.connection, context.clock).list_all()
    }
    rows = [
        [
            owners.get(contract.owner_id, ""),
            vessels.get(contract.vessel_id, ""),
            berths.get(contract.berth_id, ""),
            contract.season.value,
            plans.get(contract.rate_plan_id, ""),
            contract.period.start.isoformat(),
            contract.period.end.isoformat(),
            contract.status.value,
            str(contract.deposit),
            contract.id,
        ]
        for contract in ContractRepository(context.connection, context.clock).list_all()
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "owner",
            "registration",
            "berth",
            "season",
            "plan",
            "start",
            "end",
            "status",
            "deposit",
            "id",
        ],
        rows,
    )
    context.emit(
        {"path": str(path), "contracts": len(rows)},
        f"{len(rows)} contract(s) written to {path}",
    )
