"""Suppliers, the orders placed with them, and the lines that say what is coming."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import PurchaseOrder, PurchaseOrderLine, Supplier
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    text,
    update_row,
)

_SUPPLIER_COLUMNS = "id, name, contact, account_ref, created_at"

_ORDER_COLUMNS = "id, supplier_id, ordered_on, status, received_on, cancelled_on, note, created_at"

_LINE_COLUMNS = "id, order_id, item_id, quantity_milli, unit_cost_cents, ordinal, received_milli"


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


def _to_supplier(row: sqlite3.Row) -> Supplier:
    return Supplier(
        id=text(row, "id"),
        name=text(row, "name"),
        contact=opt_text(row, "contact"),
        account_ref=opt_text(row, "account_ref"),
        created_at=text(row, "created_at"),
    )


def _to_line(row: sqlite3.Row) -> PurchaseOrderLine:
    return PurchaseOrderLine(
        id=text(row, "id"),
        order_id=text(row, "order_id"),
        item_id=text(row, "item_id"),
        quantity_milli=integer(row, "quantity_milli"),
        unit_cost=Money(integer(row, "unit_cost_cents")),
        ordinal=integer(row, "ordinal"),
        received_milli=integer(row, "received_milli"),
    )


def _to_order(row: sqlite3.Row, lines: tuple[PurchaseOrderLine, ...]) -> PurchaseOrder:
    return PurchaseOrder(
        id=text(row, "id"),
        supplier_id=text(row, "supplier_id"),
        ordered_on=date.fromisoformat(text(row, "ordered_on")),
        status=text(row, "status"),
        received_on=_opt_day(row, "received_on"),
        cancelled_on=_opt_day(row, "cancelled_on"),
        note=opt_text(row, "note") or "",
        created_at=text(row, "created_at"),
        lines=lines,
    )


class SupplierRepository(Audited):
    def create(
        self, *, name: str, contact: str | None, account_ref: str | None, actor: str
    ) -> Supplier:
        """Put a supplier on the books, once."""
        actor = require_actor(actor)
        clean = name.strip()
        if len(clean) < 2:
            raise ValidationError("a supplier needs a name", given=clean)
        if self.by_name(clean) is not None:
            raise ConflictError("that supplier is already on the books", name=clean)
        supplier = Supplier(
            id=new_id("sup", now=self._clock.now()),
            name=clean,
            contact=(contact or "").strip() or None,
            account_ref=(account_ref or "").strip() or None,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO suppliers (id, name, contact, account_ref, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                supplier.id,
                supplier.name,
                supplier.contact,
                supplier.account_ref,
                supplier.created_at,
            ),
        )
        self.audit("store.supplier", "supplier", supplier.id, {"name": clean}, actor=actor)
        return supplier

    def get(self, supplier_id: str) -> Supplier:
        row = self._row(f"SELECT {_SUPPLIER_COLUMNS} FROM suppliers WHERE id = ?", (supplier_id,))
        if row is None:
            raise NotFoundError("no supplier with that id", supplier=supplier_id)
        return _to_supplier(row)

    def by_name(self, name: str) -> Supplier | None:
        row = self._row(
            f"SELECT {_SUPPLIER_COLUMNS} FROM suppliers WHERE name = ?", (name.strip(),)
        )
        return _to_supplier(row) if row is not None else None

    def resolve(self, reference: str) -> Supplier:
        """A supplier by id or by the name on the invoice."""
        found = self.by_name(reference)
        if found is not None:
            return found
        return self.get(reference)

    def list_all(self) -> list[Supplier]:
        rows = self._rows(f"SELECT {_SUPPLIER_COLUMNS} FROM suppliers ORDER BY name")
        return [_to_supplier(row) for row in rows]


class PurchaseOrderRepository(Audited):
    def create(
        self,
        *,
        supplier_id: str,
        ordered_on: date,
        note: str,
        lines: list[tuple[str, int, Money]],
        actor: str,
    ) -> PurchaseOrder:
        """Place an order: a supplier, a day, and what is coming."""
        actor = require_actor(actor)
        if not lines:
            raise ValidationError("an order needs at least one line")
        order_id = new_id("ord", now=self._clock.now())
        now = self._clock.now().isoformat()
        self._connection.execute(
            "INSERT INTO purchase_orders (id, supplier_id, ordered_on, status, received_on,"
            " cancelled_on, note, created_at) VALUES (?, ?, ?, 'ordered', NULL, NULL, ?, ?)",
            (order_id, supplier_id, ordered_on.isoformat(), note.strip() or None, now),
        )
        for ordinal, (item_id, quantity_milli, unit_cost) in enumerate(lines, start=1):
            if quantity_milli <= 0:
                raise ValidationError("an order line has to order something", line=ordinal)
            if unit_cost.is_negative:
                raise ValidationError("an order line cannot cost less than nothing", line=ordinal)
            self._connection.execute(
                "INSERT INTO purchase_order_lines (id, order_id, item_id, quantity_milli,"
                " unit_cost_cents, ordinal) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    new_id("oln", now=self._clock.now()),
                    order_id,
                    item_id,
                    quantity_milli,
                    unit_cost.cents,
                    ordinal,
                ),
            )
        self.audit(
            "store.order",
            "purchase_order",
            order_id,
            {"supplier": supplier_id, "lines": len(lines)},
            actor=actor,
        )
        return self.get(order_id)

    def add_line(
        self,
        order_id: str,
        *,
        item_id: str,
        quantity_milli: int,
        unit_cost: Money,
        actor: str,
    ) -> PurchaseOrder:
        """Put another line on an order the supplier has not delivered yet."""
        actor = require_actor(actor)
        order = self.get(order_id)
        if not order.open:
            raise ConflictError("that order is not open any more", order=order_id)
        if quantity_milli <= 0:
            raise ValidationError("an order line has to order something", given=quantity_milli)
        if unit_cost.is_negative:
            raise ValidationError(
                "an order line cannot cost less than nothing", given=str(unit_cost)
            )
        if any(line.item_id == item_id for line in order.lines):
            raise ConflictError("that line is already on the order", order=order_id, item=item_id)
        ordinal = max((line.ordinal for line in order.lines), default=0) + 1
        self._connection.execute(
            "INSERT INTO purchase_order_lines (id, order_id, item_id, quantity_milli,"
            " unit_cost_cents, ordinal, received_milli) VALUES (?, ?, ?, ?, ?, ?, 0)",
            (
                new_id("oln", now=self._clock.now()),
                order_id,
                item_id,
                quantity_milli,
                unit_cost.cents,
                ordinal,
            ),
        )
        self.audit(
            "store.order_line_added",
            "purchase_order",
            order_id,
            {"item": item_id, "quantity_milli": quantity_milli},
            actor=actor,
        )
        return self.get(order_id)

    def drop_line(self, order_id: str, line_id: str, *, actor: str) -> PurchaseOrder:
        """Take a line off an order the supplier cannot fill, while the rest is still coming."""
        actor = require_actor(actor)
        order = self.get(order_id)
        if not order.open:
            raise ConflictError("that order is not open any more", order=order_id)
        line = next((entry for entry in order.lines if entry.id == line_id), None)
        if line is None:
            raise NotFoundError("no line with that id on this order", line=line_id, order=order_id)
        if line.received_milli > 0:
            raise ConflictError(
                "part of that line has already arrived, so it cannot come off the order",
                line=line_id,
            )
        if len(order.lines) == 1:
            raise ConflictError("an order with one line is cancelled, not emptied", order=order_id)
        self._connection.execute("DELETE FROM purchase_order_lines WHERE id = ?", (line_id,))
        self.audit(
            "store.order_line_dropped", "purchase_order", order_id, {"line": line_id}, actor=actor
        )
        return self.get(order_id)

    def get(self, order_id: str) -> PurchaseOrder:
        row = self._row(f"SELECT {_ORDER_COLUMNS} FROM purchase_orders WHERE id = ?", (order_id,))
        if row is None:
            raise NotFoundError("no order with that id", order=order_id)
        return _to_order(row, self.lines_for(order_id))

    def lines_for(self, order_id: str) -> tuple[PurchaseOrderLine, ...]:
        rows = self._rows(
            f"SELECT {_LINE_COLUMNS} FROM purchase_order_lines WHERE order_id = ? ORDER BY ordinal",
            (order_id,),
        )
        return tuple(_to_line(row) for row in rows)

    def list_open(self) -> list[PurchaseOrder]:
        """Every order the yard is still waiting for, oldest first."""
        rows = self._rows(
            f"SELECT {_ORDER_COLUMNS} FROM purchase_orders WHERE status = 'ordered'"
            " ORDER BY ordered_on, created_at"
        )
        return [_to_order(row, self.lines_for(text(row, "id"))) for row in rows]

    def between(self, start: date, end: date) -> list[PurchaseOrder]:
        rows = self._rows(
            f"SELECT {_ORDER_COLUMNS} FROM purchase_orders WHERE ordered_on >= ? AND ordered_on < ?"
            " ORDER BY ordered_on, created_at",
            (start.isoformat(), end.isoformat()),
        )
        return [_to_order(row, self.lines_for(text(row, "id"))) for row in rows]

    def record_line_receipt(
        self, line_id: str, quantity_milli: int, *, actor: str
    ) -> PurchaseOrderLine:
        """Count what turned up against one line, which may be less than was ordered."""
        actor = require_actor(actor)
        row = self._row(
            f"SELECT {_LINE_COLUMNS} FROM purchase_order_lines WHERE id = ?", (line_id,)
        )
        if row is None:
            raise NotFoundError("no order line with that id", line=line_id)
        line = _to_line(row)
        if quantity_milli < 1:
            raise ValidationError("a delivery has to bring something", given=quantity_milli)
        if quantity_milli > line.outstanding_milli:
            raise ValidationError(
                "that is more than the order still has coming",
                line=line_id,
                outstanding_milli=line.outstanding_milli,
                given_milli=quantity_milli,
            )
        update_row(
            self._connection,
            "purchase_order_lines",
            key={"id": line_id},
            values={"received_milli": line.received_milli + quantity_milli},
        )
        self.audit(
            "store.order_line_received",
            "purchase_order",
            line.order_id,
            {"line": line_id, "quantity_milli": quantity_milli},
            actor=actor,
        )
        fresh = self._row(
            f"SELECT {_LINE_COLUMNS} FROM purchase_order_lines WHERE id = ?", (line_id,)
        )
        if fresh is None:  # pragma: no cover - the row was just written
            raise NotFoundError("no order line with that id", line=line_id)
        return _to_line(fresh)

    def mark_received(self, order_id: str, *, on: date, actor: str) -> PurchaseOrder:
        """Say the delivery came: the order stops being open."""
        actor = require_actor(actor)
        order = self.get(order_id)
        if order.status == "received":
            raise ConflictError("that order is already in", order=order_id)
        if order.status == "cancelled":
            raise ConflictError("a cancelled order cannot arrive", order=order_id)
        update_row(
            self._connection,
            "purchase_orders",
            key={"id": order_id},
            values={"status": "received", "received_on": on.isoformat()},
        )
        self.audit(
            "store.order_received", "purchase_order", order_id, {"on": on.isoformat()}, actor=actor
        )
        return self.get(order_id)

    def cancel(self, order_id: str, *, on: date, actor: str) -> PurchaseOrder:
        """Call an order off: the supplier never got it, or the yard changed its mind."""
        actor = require_actor(actor)
        order = self.get(order_id)
        if order.status != "ordered":
            raise ConflictError("only an open order can be cancelled", order=order_id)
        update_row(
            self._connection,
            "purchase_orders",
            key={"id": order_id},
            values={"status": "cancelled", "cancelled_on": on.isoformat()},
        )
        self.audit(
            "store.order_cancelled", "purchase_order", order_id, {"on": on.isoformat()}, actor=actor
        )
        return self.get(order_id)
