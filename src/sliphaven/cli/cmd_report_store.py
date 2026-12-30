"""What to buy again, and what the shelf is worth."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.store import (
    build_cover_report,
    build_order_report,
    build_reorder_report,
    build_shelf_value,
    build_shrinkage_report,
    build_spend_report,
    build_turn_report,
    build_usage_report,
)


@click.command("store-low")
@click.pass_obj
def store_low(context: AppContext) -> None:
    """Every line at or below its reorder level, with what filling the shelf would cost.

    The list that gets used on a Friday: what to buy, how much of it, and what the last delivery
    said it costs, so the order can be placed from the yard instead of from the office.
    """
    found = build_reorder_report(context.connection, context.clock)
    body = (
        table(
            ["code", "name", "on hand", "order", "cost", "instead"],
            [
                [
                    row.item.code,
                    row.item.name,
                    f"{row.item.on_hand_milli / 1000:g} {row.item.unit}",
                    f"{row.to_order_milli / 1000:g}",
                    str(row.cost),
                    row.hand_out or "-",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} line(s) to buy, {found.cost} to fill the shelf"
        if found.rows
        else "nothing on the shelf is below its reorder level"
    )
    context.emit(
        {
            "count": found.count,
            "cost_cents": found.cost.cents,
            "items": [
                {
                    "code": row.item.code,
                    "name": row.item.name,
                    "on_hand": row.item.on_hand_milli / 1000,
                    "to_order": row.to_order_milli / 1000,
                    "cost_cents": row.cost.cents,
                    "instead": [other.code for other in row.instead],
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-value")
@click.pass_obj
def store_value(context: AppContext) -> None:
    """What the shelf is worth, and how much of it is in lines to buy again."""
    found = build_shelf_value(context.connection, context.clock)
    body = (
        table(
            ["code", "name", "on hand", "worth"],
            [
                [
                    row.item.code,
                    row.item.name,
                    f"{row.item.on_hand_milli / 1000:g} {row.item.unit}",
                    str(row.worth),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.worth} on the shelf, {found.low_worth} of it in {found.low_count} line(s)"
        " below their reorder level"
        if found.rows
        else "the shelf is empty"
    )
    context.emit(
        {
            "worth_cents": found.worth.cents,
            "low_worth_cents": found.low_worth.cents,
            "low_count": found.low_count,
            "items": [
                {
                    "code": row.item.code,
                    "on_hand": row.item.on_hand_milli / 1000,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-cover")
@click.option(
    "--days",
    "days",
    default=90,
    show_default=True,
    type=click.IntRange(min=1),
    help="The window the rate of use is taken over.",
)
@click.option(
    "--within",
    default=14,
    show_default=True,
    type=click.IntRange(min=1),
    help="How many days of stock counts as running short.",
)
@click.pass_obj
def store_cover(context: AppContext, days: int, within: int) -> None:
    """How long each line's stock lasts at the rate it has been going out.

    The reorder level says when to buy again; this says whether that level is anywhere near right.
    A line with four days of stock and a level of one is bought a piece at a time and the boat waits
    a week for a fender; a line with a season of stock and a level of forty is money standing on a
    shelf. The rate comes from what was issued or written off in the window, because a delivery
    coming in is not usage.
    """
    found = build_cover_report(context.connection, context.clock, days=days, within=within)
    body = (
        table(
            ["code", "name", "on hand", "out in window", "days left"],
            [
                [
                    row.item.code,
                    row.item.name,
                    f"{row.item.on_hand_milli / 1000:g} {row.item.unit}",
                    f"{row.used_milli / 1000:g}",
                    "never" if row.days_left is None else str(row.days_left),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.short} line(s) under {within} day(s) of stock over {days} day(s),"
        f" {found.still} with nothing going out"
        if found.rows
        else "the shelf is empty"
    )
    context.emit(
        {
            "window_days": days,
            "within_days": within,
            "count": found.count,
            "short": found.short,
            "still": found.still,
            "lines": [
                {
                    "code": row.item.code,
                    "name": row.item.name,
                    "on_hand": row.item.on_hand_milli / 1000,
                    "used": row.used_milli / 1000,
                    "per_day": round(row.per_day_milli / 1000, 3),
                    "days_left": row.days_left,
                    "reorder_at": row.item.reorder_milli / 1000,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-usage")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def store_usage(context: AppContext, start: date, end: date) -> None:
    """What came off the shelf for each boat in a window, dearest first.

    The figure the office needs when a season closes and somebody asks what the yard actually spent
    on the boats: how much stock each contract took and what it was worth when it went.
    """
    found = build_usage_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["owner", "contract", "quantity", "worth"],
            [
                [row.owner_name, row.contract_id, f"{row.quantity:g}", str(row.worth)]
                for row in found.rows
            ],
        )
        + f"\n{found.count} contract(s) took stock, {found.worth} of it"
        if found.rows
        else f"nothing came off the shelf for a boat between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "worth_cents": found.worth.cents,
            "rows": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_name,
                    "quantity": row.quantity,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-shrinkage")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def store_shrinkage(context: AppContext, start: date, end: date) -> None:
    """What the shelf lost in a window: write-offs and the counts that found less.

    Stock that went missing and stock that broke are the same money, and both leave a movement
    with a reason on it. A yard that never reads them buys the same fenders twice and blames the
    contractor.
    """
    found = build_shrinkage_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["on", "code", "kind", "quantity", "worth", "note"],
            [
                [
                    row.movement.moved_on.isoformat(),
                    row.code,
                    row.movement.kind,
                    f"{row.quantity:g}",
                    str(row.worth),
                    row.movement.note or "-",
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} loss(es) worth {found.worth}: "
        f"{found.written_off} written off, {found.counted} found short"
        if found.rows
        else f"nothing came off the shelf short between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "worth_cents": found.worth.cents,
            "written_off": found.written_off,
            "counted_short": found.counted,
            "losses": [
                {
                    "on": row.movement.moved_on.isoformat(),
                    "code": row.code,
                    "kind": row.movement.kind,
                    "quantity": row.quantity,
                    "worth_cents": row.worth.cents,
                    "note": row.movement.note or None,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-turn")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def store_turn(context: AppContext, start: date, end: date) -> None:
    """What the yard actually used in a window, fastest first.

    The other half of the reorder list: a line that moved once in a season is a line to stop
    stocking, and the shelf is where the money goes to sit still.
    """
    found = build_turn_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["code", "name", "issued", "quantity", "worth"],
            [
                [
                    row.item.code,
                    row.item.name,
                    str(row.issues),
                    f"{row.quantity:g} {row.item.unit}",
                    str(row.worth),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} line(s) moved, {found.worth} of stock; "
        f"{len(found.slowest)} moved once or not at all"
        if found.rows
        else f"nothing came off the shelf between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "worth_cents": found.worth.cents,
            "slowest": [row.item.code for row in found.slowest],
            "lines": [
                {
                    "code": row.item.code,
                    "issues": row.issues,
                    "quantity": row.quantity,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-orders")
@click.pass_obj
def store_orders(context: AppContext) -> None:
    """The orders the yard is still waiting for, oldest first.

    An order that is a fortnight old is the conversation with the supplier, and an order nobody can
    name is stock the yard thinks is coming and is not.
    """
    found = build_order_report(context.connection, context.clock)
    body = (
        table(
            ["placed", "supplier", "lines", "worth", "waiting", "still coming"],
            [
                [
                    row.order.ordered_on.isoformat(),
                    row.supplier_name,
                    str(row.lines),
                    str(row.worth),
                    f"{row.days_open} day(s)",
                    f"{row.still_coming:g}" + (" (part in)" if row.part_delivered else ""),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} order(s) open, {found.worth} on its way"
        if found.rows
        else "nothing is on order"
    )
    context.emit(
        {
            "count": found.count,
            "worth_cents": found.worth.cents,
            "orders": [
                {
                    "id": row.order.id,
                    "supplier": row.supplier_name,
                    "ordered_on": row.order.ordered_on.isoformat(),
                    "lines": row.lines,
                    "worth_cents": row.worth.cents,
                    "days_open": row.days_open,
                    "outstanding": row.still_coming,
                    "part_delivered": row.part_delivered,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("store-spend")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def store_spend(context: AppContext, start: date, end: date) -> None:
    """What the shelf cost in a window, by supplier, dearest first.

    Only orders that arrived count: one still open has not cost anything yet, and a cancelled one
    never will. It is the figure a season's running costs are argued from, supplier by supplier.
    """
    found = build_spend_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["supplier", "orders", "lines", "spent"],
            [
                [row.supplier_name, str(row.orders), str(row.lines), str(row.worth)]
                for row in found.rows
            ],
        )
        + f"\n{found.orders} order(s) from {found.count} supplier(s), {found.worth} of stock"
        if found.rows
        else f"nothing was delivered between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "orders": found.orders,
            "worth_cents": found.worth.cents,
            "suppliers": [
                {
                    "supplier": row.supplier_name,
                    "orders": row.orders,
                    "lines": row.lines,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the shelf reports to the report group the other module created."""
    group = root.commands.get("report")
    if not isinstance(group, click.Group):
        raise RuntimeError("the report group has to be registered before the store reports")
    group.add_command(store_low)
    group.add_command(store_value)
    group.add_command(store_usage)
    group.add_command(store_shrinkage)
    group.add_command(store_turn)
    group.add_command(store_orders)
    group.add_command(store_cover)
    group.add_command(store_spend)
    from sliphaven.cli import cmd_report_supply

    cmd_report_supply.attach(group)
