"""Ordering the shelf, and putting the delivery on it when it comes.

The reorder list says what to buy; the order is what was actually asked for, from whom, at what
price. Without it the yard orders the same fenders twice, or waits a fortnight for a shackle nobody
wrote down, and the shelf that is supposed to be full is still empty when the contractor arrives.

So an order is placed once with its lines and a price on each, it can be cancelled while it is still
open, and receiving it puts every line on the shelf at the price that was agreed rather than at
whatever the catalogue says today.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.store import build_reorder_report
from sliphaven.domain.store import StockChange, receive_stock
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import PurchaseOrder
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.orders import PurchaseOrderRepository, SupplierRepository
from sliphaven.store.repositories.store_items import StoreItemRepository


@dataclass(frozen=True, slots=True)
class OrderLineInput:
    """What the office writes on an order line: an item, how many, and what it costs."""

    item_ref: str
    quantity_milli: int
    unit_cost: Money | None = None


@dataclass(frozen=True, slots=True)
class OrderDelivery:
    """An order that arrived, and what each line did to the shelf."""

    order: PurchaseOrder
    changes: tuple[StockChange, ...]

    @property
    def lines(self) -> int:
        return len(self.changes)

    @property
    def worth(self) -> Money:
        return Money.sum(change.worth for change in self.changes)


def place_order(
    connection: sqlite3.Connection,
    clock: Clock,
    supplier_id: str,
    *,
    on: date,
    lines: list[OrderLineInput],
    note: str,
    actor: str,
) -> PurchaseOrder:
    """Place an order with a supplier, at the price agreed on each line."""
    items = StoreItemRepository(connection, clock)
    suppliers = SupplierRepository(connection, clock)
    supplier = suppliers.get(supplier_id)
    resolved: list[tuple[str, int, Money]] = []
    for line in lines:
        item = items.resolve(line.item_ref)
        if item.retired:
            raise ConflictError(
                "that line is retired; order the one that replaced it", code=item.code
            )
        resolved.append((item.id, line.quantity_milli, line.unit_cost or item.unit_cost))
    if on > clock.today():
        raise ValidationError("an order cannot be placed on a day that has not happened", given=on)
    with transaction(connection):
        return PurchaseOrderRepository(connection, clock).create(
            supplier_id=supplier.id,
            ordered_on=on,
            note=note,
            lines=resolved,
            actor=actor,
        )


def order_what_is_low(
    connection: sqlite3.Connection,
    clock: Clock,
    supplier_id: str,
    *,
    on: date,
    note: str,
    actor: str,
) -> PurchaseOrder:
    """Place one order for everything the reorder list says to buy.

    The list is written on a Friday and the order placed on a Monday, and between the two somebody
    keys it in by hand and misses a line. This places the whole list as it stands.
    """
    found = build_reorder_report(connection, clock)
    if not found.rows:
        raise ValidationError("nothing on the shelf is below its reorder level")
    lines = [
        OrderLineInput(
            item_ref=row.item.code,
            quantity_milli=row.to_order_milli,
            unit_cost=row.item.unit_cost,
        )
        for row in found.rows
    ]
    return place_order(connection, clock, supplier_id, on=on, lines=lines, note=note, actor=actor)


def add_order_line(
    connection: sqlite3.Connection,
    clock: Clock,
    order_id: str,
    *,
    item_ref: str,
    quantity_milli: int,
    unit_cost: Money | None,
    actor: str,
) -> PurchaseOrder:
    """Put another line on an order, at the price agreed or at what the shelf says it costs."""
    items = StoreItemRepository(connection, clock)
    item = items.resolve(item_ref)
    if item.retired:
        raise ConflictError("that line is retired; order the one that replaced it", code=item.code)
    with transaction(connection):
        return PurchaseOrderRepository(connection, clock).add_line(
            order_id,
            item_id=item.id,
            quantity_milli=quantity_milli,
            unit_cost=unit_cost or item.unit_cost,
            actor=actor,
        )


def drop_order_line(
    connection: sqlite3.Connection,
    clock: Clock,
    order_id: str,
    line_id: str,
    *,
    actor: str,
) -> PurchaseOrder:
    """Take a line off an order the supplier cannot fill, while the rest is still coming."""
    with transaction(connection):
        return PurchaseOrderRepository(connection, clock).drop_line(order_id, line_id, actor=actor)


def receive_order(
    connection: sqlite3.Connection,
    clock: Clock,
    order_id: str,
    *,
    on: date,
    note: str,
    actor: str,
    lines: dict[str, int] | None = None,
) -> OrderDelivery:
    """Put a delivery on the shelf at the price the order agreed, in whole or in part.

    ``lines`` maps a line's item id to what turned up against it. Left empty, the whole order came
    in and the order closes. Given, only those lines move and the order stays open until every line
    has turned up in full, because a supplier who delivers two of three lines has not delivered.
    """
    orders = PurchaseOrderRepository(connection, clock)
    order = orders.get(order_id)
    if not order.open:
        raise ConflictError("that order is not open any more", order=order_id)
    wanted = dict(lines or {})
    by_item = {line.item_id: line for line in order.lines}
    for item_id in wanted:
        if item_id not in by_item:
            raise ValidationError("that line is not on the order", item=item_id)
    changes: list[StockChange] = []
    with transaction(connection):
        for line in order.lines:
            # A delivery that names lines delivered only those lines: the rest is still coming.
            coming = wanted.get(line.item_id, 0) if wanted else line.outstanding_milli
            if coming < 1:
                continue
            changes.append(
                receive_stock(
                    connection,
                    clock,
                    line.item_id,
                    on=on,
                    quantity_milli=coming,
                    unit_cost=line.unit_cost,
                    note=note or f"order {order.id}",
                    actor=actor,
                )
            )
            orders.record_line_receipt(line.id, coming, actor=actor)
        fresh = orders.get(order.id)
        finished = orders.mark_received(order.id, on=on, actor=actor) if fresh.complete else fresh
    return OrderDelivery(order=finished, changes=tuple(changes))


def cancel_order(
    connection: sqlite3.Connection,
    clock: Clock,
    order_id: str,
    *,
    on: date,
    actor: str,
) -> PurchaseOrder:
    """Call an order off before the delivery comes."""
    with transaction(connection):
        return PurchaseOrderRepository(connection, clock).cancel(order_id, on=on, actor=actor)
