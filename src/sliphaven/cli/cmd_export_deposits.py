"""The deposit movements as a sheet: what came in, what went back, what was kept."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.money import Money
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.deposits import DepositRepository
from sliphaven.store.repositories.owners import OwnerRepository


@export.command("deposits")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def deposits_export(context: AppContext, destination: str) -> None:
    """Write every deposit movement with the contract and owner it belongs to.

    A deposit is a liability, not income, and the sheet is what proves it: what came in, what was
    given back, what was applied to a bill and what was kept, each on the day it moved.
    """
    owners = {
        contract.id: contract.owner_id
        for contract in ContractRepository(context.connection, context.clock).list_all()
    }
    names = {
        owner.id: owner.name
        for owner in OwnerRepository(context.connection, context.clock).list_all()
    }
    rows = [
        [
            movement.moved_on.isoformat(),
            names.get(owners.get(contract_id, ""), ""),
            contract_id,
            movement.kind,
            str(movement.amount),
            movement.reason or "",
        ]
        for contract_id, movement in DepositRepository(
            context.connection, context.clock
        ).all_movements()
    ]
    path = Path(destination)
    write_csv(path, ["moved_on", "owner", "contract", "kind", "amount", "reason"], rows)
    taken = Money.sum(
        movement.amount
        for _contract, movement in DepositRepository(
            context.connection, context.clock
        ).all_movements()
        if movement.kind == "received"
    )
    context.emit(
        {"path": str(path), "movements": len(rows), "taken_cents": taken.cents},
        f"{len(rows)} deposit movement(s) written to {path}; {taken} taken in",
    )
