"""Which suppliers deliver, and which ones leave the yard waiting.

An order that takes eleven days is not a problem on its own: it is a problem when the same supplier
takes eleven days every time and the office keeps ordering from them because the catalogue is
convenient. The yard only finds that out by counting, and the count has to survive the quiet weeks
where the supplier is fine.

So this reads the orders placed in a window and puts them per supplier: how many, how many arrived,
how long they took, how many are still open, and how many arrived in pieces. It is not a rating:
it is the page the office reads before placing the Friday order.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.spec.entities import PurchaseOrder
from sliphaven.store.repositories.orders import PurchaseOrderRepository, SupplierRepository


@dataclass(frozen=True, slots=True)
class SupplierRow:
    """One supplier's orders in a window, and what they came to."""

    supplier_id: str
    name: str
    placed: int
    arrived: int
    open_now: int
    cancelled: int
    part_delivered: int
    total_days: int

    @property
    def average_days(self) -> float:
        """The days an arrived order took on average, which is the number the office acts on."""
        return round(self.total_days / self.arrived, 1) if self.arrived else 0.0

    @property
    def reliable(self) -> bool:
        """True when everything placed arrived whole and nothing is still outstanding."""
        return self.open_now == 0 and self.part_delivered == 0 and self.cancelled == 0


@dataclass(frozen=True, slots=True)
class SupplierReport:
    """Every supplier the yard ordered from in a window, slowest first."""

    start: date
    end: date
    rows: tuple[SupplierRow, ...]

    @property
    def suppliers(self) -> int:
        return len(self.rows)

    @property
    def placed(self) -> int:
        return sum(row.placed for row in self.rows)

    @property
    def open_now(self) -> int:
        return sum(row.open_now for row in self.rows)

    @property
    def slowest(self) -> int:
        """The worst average wait, which is the supplier the Friday order should avoid."""
        return max((row.total_days // row.arrived for row in self.rows if row.arrived), default=0)


def _days_to_arrive(order: PurchaseOrder) -> int:
    """The days between placing an order and the day it came in, or zero while it is still out."""
    if order.received_on is None:
        return 0
    return max((order.received_on - order.ordered_on).days, 0)


def build_supplier_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> SupplierReport:
    """The orders of a window, counted per supplier, slowest average first."""
    orders = PurchaseOrderRepository(connection, clock).between(start, end)
    suppliers = SupplierRepository(connection, clock)
    names: dict[str, str] = {}
    counted: dict[str, list[int]] = {}
    for order in orders:
        if order.supplier_id not in names:
            names[order.supplier_id] = suppliers.get(order.supplier_id).name
        row = counted.setdefault(order.supplier_id, [0, 0, 0, 0, 0, 0])
        row[0] += 1
        if order.received_on is not None:
            row[1] += 1
            row[5] += _days_to_arrive(order)
        elif order.cancelled_on is not None:
            row[3] += 1
        else:
            row[2] += 1
        if any(line.received_milli > 0 for line in order.lines) and not order.complete:
            row[4] += 1
    rows = tuple(
        SupplierRow(
            supplier_id=supplier_id,
            name=names[supplier_id],
            placed=found[0],
            arrived=found[1],
            open_now=found[2],
            cancelled=found[3],
            part_delivered=found[4],
            total_days=found[5],
        )
        for supplier_id, found in counted.items()
    )
    ordered = tuple(sorted(rows, key=lambda row: (row.average_days, row.open_now), reverse=True))
    return SupplierReport(start=start, end=end, rows=ordered)
