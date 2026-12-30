"""The shelf as a sheet: every line, and every movement in a window.

The item sheet is what the office takes to the chandlery: the code, what it is, how many there are
and what it costs, with the lines to buy again marked. The movement sheet is what answers a count
that does not match: everything that came in, went onto a boat or was written off in the window,
with the reason on each line.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.price_trend import build_price_trend
from sliphaven.domain.reports.store import build_order_report, build_usage_report
from sliphaven.domain.reports.suppliers import build_supplier_report
from sliphaven.domain.store import UNIT_STEP
from sliphaven.store.repositories.store_items import (
    StoreItemRepository,
    StoreMovementRepository,
    SubstituteRepository,
)


@export.command("store-items")
@click.option("--low", is_flag=True, help="Only the lines at or below their reorder level.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_items_export(context: AppContext, low: bool, destination: str) -> None:
    """Write the shelf, with the lines to buy again marked."""
    found = StoreItemRepository(context.connection, context.clock)
    items = found.below_reorder() if low else found.list_all()
    rows = [
        [
            item.code,
            item.name,
            item.unit,
            f"{item.on_hand_milli / UNIT_STEP:g}",
            f"{item.reorder_milli / UNIT_STEP:g}",
            str(item.unit_cost),
            str(item.unit_cost.cents * item.on_hand_milli // UNIT_STEP / 100),
            "yes" if item.on_hand_milli <= item.reorder_milli else "no",
            item.id,
        ]
        for item in items
    ]
    path = Path(destination)
    write_csv(
        path,
        ["code", "name", "unit", "on_hand", "reorder_at", "unit_cost", "worth", "buy_again", "id"],
        rows,
    )
    context.emit(
        {"path": str(path), "items": len(rows)},
        f"{len(rows)} line(s) written to {path}",
    )


@export.command("store-movements")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_movements_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write every movement on the shelf in a window, with the reason on each line."""
    movements = StoreMovementRepository(context.connection, context.clock).between(start, end)
    items = {
        item.id: item for item in StoreItemRepository(context.connection, context.clock).list_all()
    }
    rows = [
        [
            movement.moved_on.isoformat(),
            items[movement.item_id].code if movement.item_id in items else movement.item_id,
            movement.kind,
            f"{movement.quantity_milli / UNIT_STEP:g}",
            str(movement.unit_cost),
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
        ["on", "code", "kind", "quantity", "unit_cost", "contract", "berth", "note", "id"],
        rows,
    )
    context.emit(
        {"path": str(path), "movements": len(rows)},
        f"{len(rows)} movement(s) written to {path}",
    )


@export.command("store-usage")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_usage_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write what each boat took off the shelf in a window, dearest first."""
    found = build_usage_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.owner_name,
            row.contract_id,
            f"{row.quantity:g}",
            str(row.worth),
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["owner", "contract", "quantity", "worth"], rows)
    context.emit(
        {"path": str(path), "contracts": len(rows), "worth_cents": found.worth.cents},
        f"{len(rows)} contract(s) written to {path}; {found.worth} of stock",
    )


@export.command("store-orders")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_orders_export(context: AppContext, destination: str) -> None:
    """Write the orders the yard is still waiting for, with the lines on each."""
    found = build_order_report(context.connection, context.clock)
    rows = [
        [
            row.order.ordered_on.isoformat(),
            row.supplier_name,
            row.order.id,
            str(row.lines),
            str(row.worth),
            str(row.days_open),
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["placed", "supplier", "order", "lines", "worth", "days_open"], rows)
    context.emit(
        {"path": str(path), "orders": len(rows), "worth_cents": found.worth.cents},
        f"{len(rows)} order(s) written to {path}; {found.worth} on its way",
    )


@export.command("store-substitutes")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_substitutes_export(context: AppContext, destination: str) -> None:
    """Write which line the yard hands over when the one asked for is not on the shelf.

    The sheet that goes up behind the counter: the line, what stands in for it, whether that one
    is in stock, and the note the yard wrote about which way round the swap is safe. It is the
    difference between a boat waiting a week for a fender and a boat leaving with a bigger one.
    """
    items = StoreItemRepository(context.connection, context.clock)
    substitutes = SubstituteRepository(context.connection, context.clock)
    rows = []
    for item in items.list_all(include_retired=True):
        for other, note in substitutes.for_item(item.id):
            rows.append(
                [
                    item.code,
                    other.code,
                    other.name,
                    f"{other.on_hand_milli / UNIT_STEP:g}",
                    "yes" if other.on_hand_milli > 0 and not other.retired else "no",
                    note,
                ]
            )
    path = Path(destination)
    write_csv(path, ["item", "substitute", "name", "on_hand", "in_stock", "note"], rows)
    context.emit(
        {
            "path": str(path),
            "count": len(rows),
            "in_stock": sum(1 for row in rows if row[4] == "yes"),
        },
        f"{len(rows)} substitute(s) written to {path}",
    )


@export.command("supplier-reliability")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def supplier_reliability_export(
    context: AppContext, start: date, end: date, destination: str
) -> None:
    """Write the orders of a window per supplier, slowest average first.

    The sheet for the conversation about who the yard buys from: how many orders, how long they
    took, how many are still open and how many arrived in pieces. A supplier who takes eleven days
    every time is a decision the office can only make with the count in front of it.
    """
    found = build_supplier_report(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.name,
            str(row.placed),
            str(row.arrived),
            f"{row.average_days:g}",
            str(row.open_now),
            str(row.part_delivered),
            str(row.cancelled),
            row.supplier_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        ["supplier", "placed", "arrived", "average_days", "open", "part_in", "cancelled", "id"],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "suppliers": found.suppliers,
            "placed": found.placed,
            "open_now": found.open_now,
        },
        f"{found.suppliers} supplier(s) written to {path}",
    )


@export.command("store-prices")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def store_prices_export(context: AppContext, start: date, end: date, destination: str) -> None:
    """Write what each line cost month by month, biggest climb first.

    The sheet for the conversation with the chandlery: what the yard paid for a line in each month
    of the window and how far it has moved. A line that has climbed is the one to argue about before
    the season starts rather than after the spend lands.
    """
    found = build_price_trend(context.connection, context.clock, start=start, end=end)
    rows = [
        [
            row.item.code,
            row.item.name,
            month.month,
            f"{month.quantity_milli / UNIT_STEP:g}",
            str(month.unit_cost),
        ]
        for row in found.rows
        for month in row.months
    ]
    path = Path(destination)
    write_csv(path, ["code", "name", "month", "quantity", "unit_cost"], rows)
    context.emit(
        {
            "path": str(path),
            "lines": found.count,
            "climbed": found.climbed,
            "rows": len(rows),
        },
        f"{len(rows)} price line(s) written to {path}",
    )
