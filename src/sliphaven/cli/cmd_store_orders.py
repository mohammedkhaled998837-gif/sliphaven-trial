"""Suppliers and the orders placed with them: what the shelf cost and what is still coming."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

import click

from sliphaven.cli.cmd_store import _item_payload
from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.store import UNIT_STEP
from sliphaven.domain.store_orders import (
    OrderLineInput,
    add_order_line,
    cancel_order,
    drop_order_line,
    order_what_is_low,
    place_order,
    receive_order,
)
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import PurchaseOrder
from sliphaven.store.repositories.orders import PurchaseOrderRepository, SupplierRepository
from sliphaven.store.repositories.store_items import StoreItemRepository


def _item_codes(context: AppContext, order: PurchaseOrder) -> dict[str, str]:
    """The codes behind an order's item ids, which is what the person reading it knows them by."""
    items = StoreItemRepository(context.connection, context.clock)
    return {line.item_id: items.get(line.item_id).code for line in order.lines}


def register(root: click.Group) -> None:
    """Attach the supplier and order commands to the store group the other module created."""
    group = root.commands.get("store")
    if not isinstance(group, click.Group):
        raise RuntimeError("the store group has to be registered before its orders")
    items = group.commands.get("item")
    if not isinstance(items, click.Group):
        raise RuntimeError("the item group has to be registered before its reorder levels")
    items.add_command(item_level)
    from sliphaven.cli import cmd_store_substitute

    cmd_store_substitute.attach(items)
    group.add_command(supplier)
    group.add_command(order)


@click.group("supplier")
def supplier() -> None:
    """The people the yard buys the shelf from."""


@supplier.command("add")
@click.option("--name", required=True)
@click.option("--contact", default=None, help="Phone, email, or the rep's name.")
@click.option("--account", "account_ref", default=None, help="The account number they bill on.")
@click.pass_obj
def supplier_add(
    context: AppContext, name: str, contact: str | None, account_ref: str | None
) -> None:
    """Put a supplier on the books, once."""
    added = SupplierRepository(context.connection, context.clock).create(
        name=name, contact=contact, account_ref=account_ref, actor=context.require_actor()
    )
    context.emit(
        {"id": added.id, "name": added.name, "contact": added.contact},
        f"{added.name} on the books" + (f" ({added.contact})" if added.contact else ""),
    )


@supplier.command("show")
@click.argument("supplier_ref")
@click.pass_obj
def supplier_show(context: AppContext, supplier_ref: str) -> None:
    """One supplier, with the orders placed with them and what is still coming."""
    found = SupplierRepository(context.connection, context.clock).resolve(supplier_ref)
    orders = [
        order
        for order in PurchaseOrderRepository(context.connection, context.clock).list_open()
        if order.supplier_id == found.id
    ]
    body = (
        table(
            ["placed", "lines", "worth"],
            [
                [order.ordered_on.isoformat(), str(len(order.lines)), str(order.worth)]
                for order in orders
            ],
        )
        + f"\n{found.name}: {len(orders)} order(s) open"
        if orders
        else f"{found.name}: nothing on order"
    )
    context.emit(
        {
            "id": found.id,
            "name": found.name,
            "contact": found.contact,
            "account_ref": found.account_ref,
            "open_orders": [_order_payload(order) for order in orders],
        },
        body,
    )


@supplier.command("list")
@click.pass_obj
def supplier_list(context: AppContext) -> None:
    """Every supplier on the books."""
    found = SupplierRepository(context.connection, context.clock).list_all()
    body = (
        table(
            ["name", "contact", "account"],
            [[line.name, line.contact or "-", line.account_ref or "-"] for line in found],
        )
        if found
        else "no suppliers on the books"
    )
    context.emit(
        {
            "count": len(found),
            "suppliers": [
                {
                    "id": line.id,
                    "name": line.name,
                    "contact": line.contact,
                    "account_ref": line.account_ref,
                }
                for line in found
            ],
        },
        body,
    )


def _order_payload(order: object, codes: dict[str, str] | None = None) -> dict[str, object]:
    if not isinstance(order, PurchaseOrder):
        raise TypeError("an order payload needs an order")
    known = codes or {}
    return {
        "id": order.id,
        "supplier": order.supplier_id,
        "ordered_on": order.ordered_on.isoformat(),
        "status": order.status,
        "received_on": None if order.received_on is None else order.received_on.isoformat(),
        "cancelled_on": None if order.cancelled_on is None else order.cancelled_on.isoformat(),
        "worth_cents": order.worth.cents,
        "outstanding": order.outstanding_milli / UNIT_STEP,
        "lines": [
            {
                "id": line.id,
                "item": line.item_id,
                "code": known.get(line.item_id),
                "quantity": line.quantity_milli / UNIT_STEP,
                "received": line.received_milli / UNIT_STEP,
                "outstanding": line.outstanding_milli / UNIT_STEP,
                "unit_cost_cents": line.unit_cost.cents,
                "worth_cents": line.worth.cents,
            }
            for line in order.lines
        ],
    }


@click.group("order")
def order() -> None:
    """What the yard has ordered, and what is still coming."""


@order.command("add")
@click.option("--supplier", "supplier_ref", required=True)
@click.option("--item", "items", multiple=True, help="ITEM:QUANTITY[:COST], repeatable.")
@click.option("--on", "ordered_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="The order reference, in a line.")
@click.pass_obj
def order_add(
    context: AppContext,
    supplier_ref: str,
    items: tuple[str, ...],
    ordered_on: date | None,
    note: str,
) -> None:
    """Place an order with a supplier, at the price agreed on each line."""
    lines = [_line_input(raw) for raw in items]
    placed = place_order(
        context.connection,
        context.clock,
        SupplierRepository(context.connection, context.clock).resolve(supplier_ref).id,
        on=ordered_on or context.clock.today(),
        lines=lines,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        _order_payload(placed),
        f"order {placed.id} placed: {len(placed.lines)} line(s), {placed.worth}",
    )


@order.command("from-low")
@click.option("--supplier", "supplier_ref", required=True)
@click.option("--on", "ordered_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="The order reference, in a line.")
@click.pass_obj
def order_from_low(
    context: AppContext, supplier_ref: str, ordered_on: date | None, note: str
) -> None:
    """Place one order for everything the reorder list says to buy."""
    placed = order_what_is_low(
        context.connection,
        context.clock,
        SupplierRepository(context.connection, context.clock).resolve(supplier_ref).id,
        on=ordered_on or context.clock.today(),
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        _order_payload(placed),
        f"order {placed.id} placed for {len(placed.lines)} low line(s), {placed.worth}",
    )


@order.command("list")
@click.option("--open-only", is_flag=True, help="Only the orders the yard is still waiting for.")
@click.pass_obj
def order_list(context: AppContext, open_only: bool) -> None:
    """Every order still open, or everything placed in the last year."""
    repository = PurchaseOrderRepository(context.connection, context.clock)
    if open_only:
        found = repository.list_open()
    else:
        today = context.clock.today()
        found = repository.between(today.replace(year=today.year - 1), today)
    body = (
        table(
            ["placed", "supplier", "status", "lines", "worth"],
            [
                [
                    line.ordered_on.isoformat(),
                    line.supplier_id,
                    line.status,
                    str(len(line.lines)),
                    str(line.worth),
                ]
                for line in found
            ],
        )
        if found
        else "no orders"
    )
    context.emit({"count": len(found), "orders": [_order_payload(line) for line in found]}, body)


@order.command("receive")
@click.argument("order_id")
@click.option("--on", "received_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="The delivery note, in a line.")
@click.option(
    "--line",
    "line_args",
    multiple=True,
    help="ITEM:QUANTITY for a short delivery, repeatable. Without it the whole order came in.",
)
@click.pass_obj
def order_receive(
    context: AppContext,
    order_id: str,
    received_on: date | None,
    note: str,
    line_args: tuple[str, ...],
) -> None:
    """Put a delivery on the shelf at the price the order agreed, in whole or in part.

    The catalogue price moves between the order and the delivery, and the shelf has to be worth
    what was actually paid rather than what the supplier is charging this week. A supplier who
    delivers two of three lines has not delivered: `--line FEN-30:10` counts what turned up
    against it and leaves the order open with the rest still coming, so the shelf never claims stock
    it has not got and the order does not sit open for a week after the fenders arrived.
    """
    items = StoreItemRepository(context.connection, context.clock)
    wanted: dict[str, int] = {}
    for raw in line_args:
        code, _, quantity = raw.partition(":")
        if not code.strip() or not quantity.strip():
            raise click.BadParameter("a line reads ITEM:QUANTITY")
        try:
            amount = Decimal(quantity.strip())
        except InvalidOperation as exc:
            raise click.BadParameter(f"that is not a quantity: {quantity}") from exc
        wanted[items.resolve(code.strip()).id] = round(amount * UNIT_STEP)
    done = receive_order(
        context.connection,
        context.clock,
        order_id,
        on=received_on or context.clock.today(),
        note=note,
        actor=context.require_actor(),
        lines=wanted or None,
    )
    body = (
        table(
            ["item", "arrived", "at"],
            [
                [
                    change.item.code,
                    f"{change.movement.quantity_milli / UNIT_STEP:g} {change.item.unit}",
                    str(change.movement.unit_cost),
                ]
                for change in done.changes
            ],
        )
        + f"\n{done.lines} line(s) in, {done.worth} of stock on the shelf"
    )
    context.emit(
        {
            **_order_payload(done.order, _item_codes(context, done.order)),
            "arrived": [
                {
                    "item": change.item.code,
                    "quantity": change.movement.quantity_milli / UNIT_STEP,
                    "unit_cost_cents": change.movement.unit_cost.cents,
                    "on_hand": change.now_milli / UNIT_STEP,
                }
                for change in done.changes
            ],
            "worth_cents": done.worth.cents,
        },
        body,
    )


@order.command("line")
@click.argument("order_id")
@click.option("--item", "item_ref", required=True, help="The line to add, by code.")
@click.option("--quantity", required=True, type=float, help="How much more to order.")
@click.option("--cost", "unit_cost", default=None, type=MoneyParam(), help="What was agreed each.")
@click.pass_obj
def order_line(
    context: AppContext,
    order_id: str,
    item_ref: str,
    quantity: float,
    unit_cost: Money | None,
) -> None:
    """Put another line on an order the supplier has not delivered yet.

    The chandlery says it can get the shackles after all, or the yard notices on the phone that
    the order needs the paint as well. Adding the line to the order it belongs to keeps the
    delivery, the price and the outstanding count on one record instead of a second order.
    """
    changed = add_order_line(
        context.connection,
        context.clock,
        order_id,
        item_ref=item_ref,
        quantity_milli=round(quantity * UNIT_STEP),
        unit_cost=unit_cost,
        actor=context.require_actor(),
    )
    context.emit(
        _order_payload(changed, _item_codes(context, changed)),
        f"order {changed.id} now carries {len(changed.lines)} line(s)",
    )


@order.command("drop-line")
@click.argument("order_id")
@click.argument("line_id")
@click.pass_obj
def order_drop_line(context: AppContext, order_id: str, line_id: str) -> None:
    """Take a line off an order the supplier cannot fill, while the rest is still coming.

    A line part of which has already arrived cannot come off: the shelf is holding it and the
    count would lose it. An order emptied of every line is cancelled, not left standing empty.
    """
    changed = drop_order_line(
        context.connection, context.clock, order_id, line_id, actor=context.require_actor()
    )
    context.emit(
        _order_payload(changed, _item_codes(context, changed)),
        f"order {changed.id} now carries {len(changed.lines)} line(s)",
    )


@order.command("cancel")
@click.argument("order_id")
@click.option("--on", "cancelled_on", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def order_cancel(context: AppContext, order_id: str, cancelled_on: date | None) -> None:
    """Call an order off before the delivery comes."""
    gone = cancel_order(
        context.connection,
        context.clock,
        order_id,
        on=cancelled_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(_order_payload(gone), f"order {gone.id} cancelled on {gone.cancelled_on}")


@order.command("show")
@click.argument("order_id")
@click.pass_obj
def order_show(context: AppContext, order_id: str) -> None:
    """One order with its lines, and where it has got to."""
    found = PurchaseOrderRepository(context.connection, context.clock).get(order_id)
    items = {
        line.id: line for line in StoreItemRepository(context.connection, context.clock).list_all()
    }
    body = (
        table(
            ["item", "quantity", "cost", "worth"],
            [
                [
                    items[line.item_id].code if line.item_id in items else line.item_id,
                    f"{line.quantity_milli / UNIT_STEP:g}",
                    str(line.unit_cost),
                    str(line.worth),
                ]
                for line in found.lines
            ],
        )
        + f"\n{found.status} on {found.ordered_on}: {len(found.lines)} line(s), {found.worth}"
    )
    context.emit(_order_payload(found, _item_codes(context, found)), body)


def _line_input(raw: str) -> OrderLineInput:
    """Read one ITEM:QUANTITY[:COST] argument into an order line."""

    parts = [part.strip() for part in raw.split(":")]
    if len(parts) < 2 or not parts[0]:
        raise ValidationError("an order line reads ITEM:QUANTITY[:COST]", given=raw)
    try:
        quantity = Decimal(parts[1])
    except InvalidOperation as exc:
        raise ValidationError("that quantity is not a number", given=raw) from exc
    if quantity <= 0:
        raise ValidationError("an order line has to order something", given=raw)
    cost = None
    if len(parts) > 2 and parts[2]:
        try:
            cost = Money(round(Decimal(parts[2]) * 100))
        except InvalidOperation as exc:
            raise ValidationError("that cost is not a number", given=raw) from exc
    return OrderLineInput(
        item_ref=parts[0], quantity_milli=round(quantity * UNIT_STEP), unit_cost=cost
    )


@click.command("level")
@click.argument("item_ref")
@click.option(
    "--at", "level", required=True, type=float, help="How many to have before buying more."
)
@click.pass_obj
def item_level(context: AppContext, item_ref: str, level: float) -> None:
    """Set the level a line is bought again at, which is a decision and not a count.

    The level is where the shelf should never quietly fall below: two fenders for a boat the yard
    knows, a box of shackles for a season. Left at one the line is bought a piece at a time and the
    boat waits a week for a fender; set too high it is money standing on a shelf. Either way it is
    the yard's decision, written down once, and the reorder list does the rest.
    """
    repository = StoreItemRepository(context.connection, context.clock)
    line = repository.resolve(item_ref)
    was = line.reorder_milli
    changed = repository.set_level(line.id, round(level * UNIT_STEP), actor=context.require_actor())
    context.emit(
        {**_item_payload(changed), "was_milli": was},
        f"{changed.code} bought again at {changed.reorder_milli / UNIT_STEP:g} {changed.unit}",
    )
