"""Two questions about the shelf: what to buy, and what is sitting on it.

The reorder list is the one that gets used on a Friday: every line at or below the level it should
be bought again at, with what the last delivery cost, so the order can be placed from the yard
rather than from the office. The value list is the one the accountant asks for: what the shelf is
worth at the price each line carries, and how much of that is in lines about to be bought again.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock, SystemClock
from sliphaven.domain.store import UNIT_STEP
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import PurchaseOrder, StoreItem, StoreMovement
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.orders import PurchaseOrderRepository, SupplierRepository
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.store_items import (
    StoreItemRepository,
    StoreMovementRepository,
    SubstituteRepository,
)


@dataclass(frozen=True, slots=True)
class ReorderRow:
    """One line to buy again, and what it would cost to put it back to its level."""

    item: StoreItem
    short_milli: int
    instead: tuple[StoreItem, ...] = ()

    @property
    def hand_out(self) -> str:
        """What the counter hands over instead, or an empty line when nothing stands in."""
        return ", ".join(other.code for other in self.instead)

    @property
    def short(self) -> float:
        return self.short_milli / UNIT_STEP

    @property
    def to_order_milli(self) -> int:
        """Enough to bring the shelf back to twice its level, or one unit when that is less."""
        return max(self.short_milli, self.item.reorder_milli or UNIT_STEP)

    @property
    def cost(self) -> Money:
        return Money(self.item.unit_cost.cents * self.to_order_milli // UNIT_STEP)


@dataclass(frozen=True, slots=True)
class ReorderReport:
    """The shopping list, and what it would cost to fill it."""

    rows: tuple[ReorderRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def cost(self) -> Money:
        return Money.sum(row.cost for row in self.rows)


@dataclass(frozen=True, slots=True)
class ShelfRow:
    """One line and what the shelf holds of it, in money."""

    item: StoreItem

    @property
    def worth(self) -> Money:
        return Money(self.item.unit_cost.cents * self.item.on_hand_milli // UNIT_STEP)


@dataclass(frozen=True, slots=True)
class ShelfValue:
    """What the whole shelf is worth, and how much of it is below its reorder level."""

    rows: tuple[ShelfRow, ...]

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def low_worth(self) -> Money:
        """The value in lines that have to be bought again, which is the value about to be spent."""
        return Money.sum(
            row.worth for row in self.rows if row.item.on_hand_milli <= row.item.reorder_milli
        )

    @property
    def low_count(self) -> int:
        return sum(1 for row in self.rows if row.item.on_hand_milli <= row.item.reorder_milli)


def build_reorder_report(connection: sqlite3.Connection, clock: Clock) -> ReorderReport:
    """Every line at or below its reorder level, with what it would cost to fill the shelf."""
    items = StoreItemRepository(connection, clock).below_reorder()
    substitutes = SubstituteRepository(connection, clock)
    rows = tuple(
        ReorderRow(
            item=item,
            short_milli=max(item.reorder_milli - item.on_hand_milli, 0),
            # What is on the shelf right now is what the counter can actually hand over.
            instead=tuple(other for other, _note in substitutes.in_stock_for(item.id)),
        )
        for item in items
    )
    return ReorderReport(rows=rows)


@dataclass(frozen=True, slots=True)
class CoverRow:
    """One line, how fast it moves, and how long the shelf holds out at that rate."""

    item: StoreItem
    used_milli: int
    days: int

    @property
    def per_day_milli(self) -> float:
        """What leaves the shelf in a day, averaged over the window."""
        return self.used_milli / self.days if self.days else 0.0

    @property
    def days_left(self) -> int | None:
        """The days the shelf covers at the rate it goes out, or None when nothing leaves."""
        if self.per_day_milli <= 0:
            return None
        return int(self.item.on_hand_milli // self.per_day_milli)


@dataclass(frozen=True, slots=True)
class CoverReport:
    """How long the shelf holds out, line by line, at the rate it has been leaving."""

    days: int
    rows: tuple[CoverRow, ...]
    window: int

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def short(self) -> int:
        """The lines with less than a fortnight of stock at the rate they are going out."""
        return sum(
            1 for row in self.rows if row.days_left is not None and row.days_left < self.window
        )

    @property
    def still(self) -> int:
        """The lines nothing has left in the window, which is stock sitting still."""
        return sum(1 for row in self.rows if row.days_left is None)


def build_cover_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    days: int = 90,
    within: int = 14,
) -> CoverReport:
    """How long each line's stock lasts at the rate it has been going out.

    The reorder level says when to buy again; this says whether that level is anywhere near right.
    A line with four days of stock and a level of one is bought a piece at a time and the boat
    waits; a line with a season of stock and a level of forty is money standing on a shelf. Only
    what was issued or written off counts as leaving: a delivery coming in is not usage, and a count
    that corrects the shelf is not a boat taking a fender.
    """
    if days < 1:
        raise ValidationError("a window under a day says nothing about usage", given=days)
    today = clock.today()
    start = date.fromordinal(today.toordinal() - days)
    tomorrow = date.fromordinal(today.toordinal() + 1)
    movements = StoreMovementRepository(connection, clock).between(start, tomorrow)
    used: dict[str, int] = {}
    for movement in movements:
        if movement.kind not in ("issued", "written_off"):
            continue
        used[movement.item_id] = used.get(movement.item_id, 0) + movement.quantity_milli
    rows = tuple(
        CoverRow(item=item, used_milli=used.get(item.id, 0), days=days)
        for item in StoreItemRepository(connection, clock).list_all()
    )
    ordered = tuple(sorted(rows, key=lambda row: _cover_sort(row), reverse=True))
    return CoverReport(days=days, rows=ordered, window=within)


def _cover_sort(row: CoverRow) -> int:
    """Sort key: the lines closest to running out first, and the still ones last of all."""
    left = row.days_left
    return 10**9 if left is None else -left


def build_shelf_value(connection: sqlite3.Connection, clock: Clock) -> ShelfValue:
    """What the shelf is worth at the price each line carries."""
    items = StoreItemRepository(connection, clock).list_all()
    return ShelfValue(rows=tuple(ShelfRow(item=item) for item in items))


@dataclass(frozen=True, slots=True)
class UsageRow:
    """What one boat took off the shelf in a window, and what it was worth."""

    contract_id: str
    owner_name: str
    quantity_milli: int
    worth: Money

    @property
    def quantity(self) -> float:
        return self.quantity_milli / UNIT_STEP


@dataclass(frozen=True, slots=True)
class UsageReport:
    """The shelf's issues in a window, grouped by the boat they went onto."""

    start: date
    end: date
    rows: tuple[UsageRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)


def build_usage_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> UsageReport:
    """What came off the shelf for each boat in a window, dearest first."""
    movements = StoreMovementRepository(connection, clock).between(start, end)
    contracts = ContractRepository(connection, clock)
    owners = OwnerRepository(connection, clock)
    grouped: dict[str, tuple[int, int]] = {}
    for movement in movements:
        if movement.kind != "issued" or movement.contract_id is None:
            continue
        quantity, worth = grouped.get(movement.contract_id, (0, 0))
        grouped[movement.contract_id] = (
            quantity + movement.quantity_milli,
            worth + movement.unit_cost.cents * movement.quantity_milli // UNIT_STEP,
        )
    rows: list[UsageRow] = []
    for contract_id, (quantity, worth) in grouped.items():
        contract = contracts.get(contract_id)
        rows.append(
            UsageRow(
                contract_id=contract_id,
                owner_name=owners.get(contract.owner_id).name,
                quantity_milli=quantity,
                worth=Money(worth),
            )
        )
    rows.sort(key=lambda row: (-row.worth.cents, row.owner_name))
    return UsageReport(start=start, end=end, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class LossRow:
    """One loss off the shelf, with the reason on it."""

    movement: StoreMovement
    code: str

    @property
    def quantity(self) -> float:
        return self.movement.quantity_milli / UNIT_STEP

    @property
    def worth(self) -> Money:
        return Money(self.movement.unit_cost.cents * self.movement.quantity_milli // UNIT_STEP)


@dataclass(frozen=True, slots=True)
class ShrinkageReport:
    """What the shelf lost in a window, and what the losses were worth."""

    start: date
    end: date
    rows: tuple[LossRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def written_off(self) -> int:
        return sum(1 for row in self.rows if row.movement.kind == "written_off")

    @property
    def counted(self) -> int:
        return sum(1 for row in self.rows if row.movement.kind == "counted")


def build_shrinkage_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> ShrinkageReport:
    """Every write-off and every count that found less than the shelf said, in a window."""
    movements = StoreMovementRepository(connection, clock).between(start, end)
    items = {item.id: item for item in StoreItemRepository(connection, clock).list_all()}
    rows = tuple(
        LossRow(
            movement=movement,
            code=items[movement.item_id].code if movement.item_id in items else "",
        )
        for movement in movements
        if movement.kind == "written_off"
        or (movement.kind == "counted" and movement.note.lower().find("down") >= 0)
    )
    return ShrinkageReport(start=start, end=end, rows=rows)


@dataclass(frozen=True, slots=True)
class TurnRow:
    """One line and how fast it moved in the window."""

    item: StoreItem
    issues: int
    quantity_milli: int
    worth: Money

    @property
    def quantity(self) -> float:
        return self.quantity_milli / UNIT_STEP


@dataclass(frozen=True, slots=True)
class TurnReport:
    """What the yard actually used in a window, fastest first."""

    start: date
    end: date
    months: float
    rows: tuple[TurnRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def slowest(self) -> tuple[TurnRow, ...]:
        """The lines that moved once or not at all, which are the ones to stop stocking."""
        return tuple(row for row in self.rows if row.issues <= 1)


def build_turn_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> TurnReport:
    """What came off the shelf for a boat in a window, fastest first."""
    movements = StoreMovementRepository(connection, clock).between(start, end)
    items = {item.id: item for item in StoreItemRepository(connection, clock).list_all()}
    counts: dict[str, tuple[int, int, int]] = {}
    for movement in movements:
        if movement.kind != "issued":
            continue
        issues, quantity, worth = counts.get(movement.item_id, (0, 0, 0))
        counts[movement.item_id] = (
            issues + 1,
            quantity + movement.quantity_milli,
            worth + movement.unit_cost.cents * movement.quantity_milli // UNIT_STEP,
        )
    rows = [
        TurnRow(item=items[item_id], issues=issues, quantity_milli=quantity, worth=Money(worth))
        for item_id, (issues, quantity, worth) in counts.items()
        if item_id in items
    ]
    rows.sort(key=lambda row: (-row.quantity_milli, row.item.code))
    return TurnReport(start=start, end=end, months=(end - start).days / 30.0, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class OrderRow:
    """One order and what is on it, with the supplier named."""

    order: PurchaseOrder
    supplier_name: str
    lines: int
    worth: Money

    @property
    def days_open(self) -> int:
        """How long the yard has been waiting: the only thing an open order is judged on."""
        return (SystemClock().today() - self.order.ordered_on).days

    @property
    def still_coming(self) -> float:
        """How much of the order the supplier still owes, in the unit each line is sold in."""
        return self.order.outstanding_milli / 1000

    @property
    def part_delivered(self) -> bool:
        """True when something has turned up and something has not, which is the order to chase."""
        return any(line.received_milli > 0 for line in self.order.lines) and not self.order.complete


@dataclass(frozen=True, slots=True)
class OrderReport:
    """The orders still coming, oldest first, and what they are worth."""

    rows: tuple[OrderRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)


def build_order_report(
    connection: sqlite3.Connection,
    clock: Clock,
) -> OrderReport:
    """Every order still open, oldest first, with the supplier and what it is worth."""
    orders = PurchaseOrderRepository(connection, clock).list_open()
    suppliers = SupplierRepository(connection, clock)
    names: dict[str, str] = {}
    rows: list[OrderRow] = []
    for order in orders:
        if order.supplier_id not in names:
            names[order.supplier_id] = suppliers.get(order.supplier_id).name
        rows.append(
            OrderRow(
                order=order,
                supplier_name=names[order.supplier_id],
                lines=len(order.lines),
                worth=order.worth,
            )
        )
    return OrderReport(rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class SpendRow:
    """What one supplier cost the yard in a window."""

    supplier_name: str
    orders: int
    lines: int
    worth: Money


@dataclass(frozen=True, slots=True)
class SpendReport:
    """What the shelf cost in a window, by supplier, dearest first."""

    start: date
    end: date
    rows: tuple[SpendRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def orders(self) -> int:
        return sum(row.orders for row in self.rows)


def build_spend_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> SpendReport:
    """What each supplier was paid for the shelf in a window, dearest first.

    Only orders that arrived count: an order that is still open has not cost anything yet, and one
    that was cancelled never will.
    """
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    orders = PurchaseOrderRepository(connection, clock).between(start, end)
    suppliers = SupplierRepository(connection, clock)
    grouped: dict[str, tuple[int, int, int]] = {}
    for order in orders:
        if order.status != "received":
            continue
        name = suppliers.get(order.supplier_id).name
        count, lines, worth = grouped.get(name, (0, 0, 0))
        grouped[name] = (count + 1, lines + len(order.lines), worth + order.worth.cents)
    rows = [
        SpendRow(supplier_name=name, orders=count, lines=lines, worth=Money(worth))
        for name, (count, lines, worth) in grouped.items()
    ]
    rows.sort(key=lambda row: (-row.worth.cents, row.supplier_name))
    return SpendReport(start=start, end=end, rows=tuple(rows))
