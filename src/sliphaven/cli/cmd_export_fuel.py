"""The fuel dock as sheets: every movement, and the sales with what they made.

The movement sheet is what a supplier's query is answered from: everything that came into the tank,
everything that went out of it and everything a dip or a loss changed, with the price on each line.
The sales sheet is the pump's takings, with the cost of what went out of the tank beside it, so the
margin is on the same line as the money.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.fuel import (
    build_customer_report,
    build_dip_report,
    build_fuel_sales,
)
from sliphaven.store.repositories.fuel import FuelMovementRepository, FuelTankRepository


@export.command("fuel-movements")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def fuel_movements_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write every movement on the dock in a window, with the price on each line."""
    movements = FuelMovementRepository(context.connection, context.clock).between(start, end)
    found = FuelTankRepository(context.connection, context.clock).list_all()
    tanks = {tank.id: tank for tank in found}
    rows = [
        [
            movement.moved_on.isoformat(),
            tanks[movement.tank_id].code if movement.tank_id in tanks else movement.tank_id,
            movement.kind,
            f"{movement.litres:g}",
            f"{movement.price_cents_per_litre / 100:.2f}",
            f"{movement.cost_cents_per_litre / 100:.2f}",
            str(movement.taken.cents / 100),
            movement.contract_id or "",
            movement.berth_id or "",
            movement.note,
            movement.id,
        ]
        for movement in movements
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "on",
            "tank",
            "kind",
            "litres",
            "price",
            "cost",
            "taken",
            "contract",
            "berth",
            "note",
            "id",
        ],
        rows,
    )
    context.emit(
        {"path": str(path), "movements": len(rows)},
        f"{len(rows)} movement(s) written to {path}",
    )


@export.command("fuel-sales")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def fuel_sales_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the sales off the dock in a window, with what the litre made on each."""
    found = build_fuel_sales(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.movement.moved_on.isoformat(),
            row.tank_code,
            f"{row.movement.litres:g}",
            f"{row.movement.price_cents_per_litre / 100:.2f}",
            str(row.taken),
            str(row.margin),
            row.movement.contract_id or "",
            row.movement.berth_id or "",
            row.movement.note,
            row.movement.id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        ["on", "tank", "litres", "price", "taken", "margin", "contract", "berth", "note", "id"],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "sales": len(rows),
            "taken_cents": found.taken.cents,
            "margin_cents": found.margin.cents,
        },
        f"{len(rows)} sale(s) written to {path}; {found.taken} taken, {found.margin} of it margin",
    )


@export.command("fuel-customers")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def fuel_customers_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write what each boat took off the dock in a window, dearest first."""
    found = build_customer_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.owner_name,
            row.contract_id,
            str(row.sales),
            f"{row.litres:g}",
            str(row.taken),
            str(row.margin),
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["owner", "contract", "sales", "litres", "taken", "margin"], rows)
    context.emit(
        {
            "path": str(path),
            "boats": len(rows),
            "litres": found.litres,
            "taken_cents": found.taken.cents,
        },
        f"{len(rows)} boat(s) written to {path}; {found.litres:g} litres on account",
    )


@export.command("fuel-dips")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def fuel_dips_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write the dips of a window tank by tank, with the direction each one found.

    The sheet for the conversation with whoever fills the tanks: which gauges read high, which read
    low, and by how much over the window. A tank dipped down every time is fuel paid for and never
    sold, and the row is the argument for looking at the gauge rather than the pump.
    """
    found = build_dip_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.tank_code,
            str(row.dips),
            f"{row.up:g}",
            f"{row.down:g}",
            f"{row.net_milli / 1000:g}",
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["tank", "dips", "up_litres", "down_litres", "net_litres"], rows)
    context.emit(
        {
            "path": str(path),
            "dips": found.dips,
            "tanks": found.tanks,
            "net_litres": found.net_milli / 1000,
        },
        f"{found.dips} dip(s) on {found.tanks} tank(s) written to {path}",
    )
