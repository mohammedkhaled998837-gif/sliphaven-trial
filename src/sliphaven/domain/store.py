"""The shelf: what comes in, what goes onto a boat, and what has to be bought again.

A yard buys fenders by the dozen and uses them one at a time, and the count on the shelf is the only
thing standing between a contractor asking for a shackle and the office saying yes and then finding
out there are none. So every change is a movement with a reason on it: received from the supplier,
issued to a contract, written off as damaged, or counted against what the shelf really holds.

Issuing to a boat refuses to go below zero. A shelf that says minus two fenders is not a stock
figure, it is a count nobody has done, and the movement that should have been recorded first is
missing.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.domain.invoicing.charges import AddedCharge, add_charge
from sliphaven.errors import ConflictError, RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import StoreItem, StoreMovement
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.connection import transaction
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.store_items import (
    StoreItemRepository,
    StoreMovementRepository,
    SubstituteRepository,
)

#: Quantities are kept in thousandths so a shelf can hold two and a half litres of something.
UNIT_STEP = 1000


@dataclass(frozen=True, slots=True)
class StockChange:
    """What a movement did to the shelf, before and after."""

    movement: StoreMovement
    item: StoreItem
    was_milli: int

    @property
    def now_milli(self) -> int:
        return self.item.on_hand_milli

    @property
    def difference_milli(self) -> int:
        return self.now_milli - self.was_milli

    @property
    def worth(self) -> Money:
        """What the movement was worth at the price on the shelf that day."""
        return Money(self.movement.unit_cost.cents * self.movement.quantity_milli // UNIT_STEP)


def receive_stock(
    connection: sqlite3.Connection,
    clock: Clock,
    item_id: str,
    *,
    on: date,
    quantity_milli: int,
    unit_cost: Money | None,
    note: str,
    actor: str,
) -> StockChange:
    """Put stock on the shelf, at a new price when the supplier moved."""
    items = StoreItemRepository(connection, clock)
    item = items.get(item_id)
    if unit_cost is not None and unit_cost.is_negative:
        raise ValidationError("an item cannot cost less than nothing", given=str(unit_cost))
    price = unit_cost or item.unit_cost
    with transaction(connection):
        if unit_cost is not None and unit_cost != item.unit_cost:
            items.set_price(item.id, unit_cost, actor=actor)
        movement = _move(
            connection,
            clock,
            item,
            on=on,
            kind="received",
            quantity_milli=quantity_milli,
            unit_cost=price,
            note=note,
            contract_id=None,
            berth_id=None,
            actor=actor,
        )
        changed = items.get(item.id)
    return StockChange(movement=movement, item=changed, was_milli=item.on_hand_milli)


def issue_stock(
    connection: sqlite3.Connection,
    clock: Clock,
    item_id: str,
    *,
    on: date,
    quantity_milli: int,
    contract_id: str | None,
    berth_id: str | None,
    note: str,
    actor: str,
) -> StockChange:
    """Take stock off the shelf for a boat, refusing to go below what is there."""
    items = StoreItemRepository(connection, clock)
    item = items.get(item_id)
    if quantity_milli > item.on_hand_milli:
        instead = _in_stock_substitutes(connection, clock, item.id)
        raise RuleViolation(
            "there is not that much on the shelf"
            + (f"; {', '.join(instead)} would stand in" if instead else ""),
            item=item.code,
            on_hand_milli=item.on_hand_milli,
            asked_milli=quantity_milli,
            instead=instead,
        )
    if (contract_id is None) == (berth_id is None):
        raise ValidationError("an issue goes to a contract or to a berth, not to neither")
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            item,
            on=on,
            kind="issued",
            quantity_milli=quantity_milli,
            unit_cost=item.unit_cost,
            note=note,
            contract_id=contract_id,
            berth_id=berth_id,
            actor=actor,
        )
        changed = items.get(item.id)
    return StockChange(movement=movement, item=changed, was_milli=item.on_hand_milli)


def write_off_stock(
    connection: sqlite3.Connection,
    clock: Clock,
    item_id: str,
    *,
    on: date,
    quantity_milli: int,
    note: str,
    actor: str,
) -> StockChange:
    """Take damaged stock off the shelf, with the reason written on the movement."""
    items = StoreItemRepository(connection, clock)
    item = items.get(item_id)
    if not note.strip():
        raise ValidationError("a write-off needs to say what happened to it")
    if quantity_milli > item.on_hand_milli:
        raise RuleViolation(
            "there is not that much on the shelf",
            item=item.code,
            on_hand_milli=item.on_hand_milli,
            asked_milli=quantity_milli,
        )
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            item,
            on=on,
            kind="written_off",
            quantity_milli=quantity_milli,
            unit_cost=item.unit_cost,
            note=note,
            contract_id=None,
            berth_id=None,
            actor=actor,
        )
        changed = items.get(item.id)
    return StockChange(movement=movement, item=changed, was_milli=item.on_hand_milli)


def count_stock(
    connection: sqlite3.Connection,
    clock: Clock,
    item_id: str,
    *,
    on: date,
    counted_milli: int,
    note: str,
    actor: str,
) -> StockChange:
    """Write what the shelf really holds, and record the difference as the count found it."""
    items = StoreItemRepository(connection, clock)
    item = items.get(item_id)
    if counted_milli < 0:
        raise ValidationError("a count cannot be negative", given=counted_milli)
    difference = counted_milli - item.on_hand_milli
    if difference == 0:
        raise ValidationError("the count matches what the shelf said", item=item.code)
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            item,
            on=on,
            kind="counted",
            quantity_milli=abs(difference),
            unit_cost=item.unit_cost,
            note=f"counted {'up' if difference > 0 else 'down'}" + (f": {note}" if note else ""),
            contract_id=None,
            berth_id=None,
            actor=actor,
            counted_to_milli=counted_milli,
        )
        changed = items.get(item.id)
    return StockChange(movement=movement, item=changed, was_milli=item.on_hand_milli)


def _in_stock_substitutes(connection: sqlite3.Connection, clock: Clock, item_id: str) -> list[str]:
    """The lines the counter can hand over instead, which is what the refusal should say."""
    return [
        other.code for other, _note in SubstituteRepository(connection, clock).in_stock_for(item_id)
    ]


def _move(
    connection: sqlite3.Connection,
    clock: Clock,
    item: StoreItem,
    *,
    on: date,
    kind: str,
    quantity_milli: int,
    unit_cost: Money,
    note: str,
    contract_id: str | None,
    berth_id: str | None,
    actor: str,
    counted_to_milli: int | None = None,
) -> StoreMovement:
    """Record one movement and move the shelf count with it."""
    if on > clock.today():
        raise ValidationError("stock cannot move on a day that has not happened", given=on)
    movement = StoreMovementRepository(connection, clock).record(
        item_id=item.id,
        moved_on=on,
        kind=kind,
        quantity_milli=quantity_milli,
        unit_cost=unit_cost,
        contract_id=contract_id,
        berth_id=berth_id,
        note=note,
        actor=actor,
    )
    after = _after(
        item, kind=kind, quantity_milli=quantity_milli, counted_to_milli=counted_to_milli
    )
    connection.execute(
        "UPDATE store_items SET on_hand_milli = ?, updated_at = ? WHERE id = ?",
        (after, clock.now().isoformat(), item.id),
    )
    return movement


def _after(
    item: StoreItem,
    *,
    kind: str,
    quantity_milli: int,
    counted_to_milli: int | None,
) -> int:
    """What the shelf holds once this movement has happened."""
    if kind == "counted":
        return counted_to_milli if counted_to_milli is not None else item.on_hand_milli
    if kind == "received":
        return item.on_hand_milli + quantity_milli
    return item.on_hand_milli - quantity_milli


@dataclass(frozen=True, slots=True)
class StockCharge:
    """Stock off the shelf and the money it put on a bill."""

    change: StockChange
    added: AddedCharge


def charge_stock_to_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    item_id: str,
    *,
    on: date,
    quantity_milli: int,
    note: str,
    actor: str,
) -> StockCharge:
    """Take the stock off the shelf and put what it is worth on the invoice it belongs on.

    The two halves go in one transaction: a charge on a bill for a fender that is still on the shelf
    is stock the yard has been paid for and still owns, and a fender off the shelf with no charge on
    it is money the office has given away.
    """
    invoices = InvoiceRepository(connection, clock)
    invoice = invoices.get(invoice_id)
    items = StoreItemRepository(connection, clock)
    item = items.get(item_id)
    worth = Money(item.unit_cost.cents * quantity_milli // UNIT_STEP)
    description = f"{quantity_milli / UNIT_STEP:g} x {item.code} {item.name}"
    with transaction(connection):
        change = issue_stock(
            connection,
            clock,
            item.id,
            on=on,
            quantity_milli=quantity_milli,
            contract_id=invoice.subject_id if invoice.subject_kind == "contract" else None,
            berth_id=None,
            note=note or description,
            actor=actor,
        )
        added = add_charge(
            connection,
            clock,
            invoice.id,
            kind=ChargeKind.ADJUSTMENT,
            description=description,
            amount=worth,
            on=on,
            actor=actor,
        )
    return StockCharge(change=change, added=added)


@dataclass(frozen=True, slots=True)
class ItemMerge:
    """Two codes that were the same thing, and the line that now carries both."""

    kept: StoreItem
    gone: StoreItem
    moved_movements: int

    @property
    def stock_added_milli(self) -> int:
        return self.gone.on_hand_milli


@dataclass(frozen=True, slots=True)
class SheetLine:
    """One line of a contractor's list, and what it took off the shelf."""

    line: int
    code: str
    quantity_milli: int
    worth: Money

    @property
    def quantity(self) -> float:
        return self.quantity_milli / UNIT_STEP


@dataclass(frozen=True, slots=True)
class SheetIssue:
    """A whole sheet issued in one sitting, or the sheet it would have issued."""

    lines: tuple[SheetLine, ...]
    dry_run: bool

    @property
    def count(self) -> int:
        return len(self.lines)

    @property
    def worth(self) -> Money:
        return Money.sum(line.worth for line in self.lines)


def issue_sheet(
    connection: sqlite3.Connection,
    clock: Clock,
    source: str,
    *,
    on: date,
    actor: str,
    dry_run: bool = False,
) -> SheetIssue:
    """Issue a sheet of stock in one sitting: code, quantity, and the contract or berth it went to.

    A contractor's list arrives as a spreadsheet, and keying it one command at a time is how half
    of it ends up on the shelf and half of it on a bill. The whole sheet goes in one transaction: a
    line that cannot be issued stops the run and names the line, and nothing is half-issued.
    """
    items = StoreItemRepository(connection, clock)
    contracts = ContractRepository(connection, clock)
    issued: list[SheetLine] = []
    for row in read_rows(Path(source), ("code", "quantity")):
        item = items.resolve(row.values["code"])
        quantity = _quantity(row.values["quantity"], line=row.line)
        contract_id = row.values.get("contract") or None
        berth_ref = row.values.get("berth") or None
        if contract_id is not None:
            contract_id = contracts.get(contract_id).id
        if berth_ref is not None:
            berth_ref = resolve.berth(connection, clock, berth_ref).id
        if (contract_id is None) == (berth_ref is None):
            raise ValidationError(
                "a sheet line names a contract or a berth, and only one", line=row.line
            )
        if dry_run:
            issued.append(
                SheetLine(
                    line=row.line,
                    code=item.code,
                    quantity_milli=quantity,
                    worth=Money(item.unit_cost.cents * quantity // UNIT_STEP),
                )
            )
            continue
        try:
            change = issue_stock(
                connection,
                clock,
                item.id,
                on=on,
                quantity_milli=quantity,
                contract_id=contract_id,
                berth_id=berth_ref,
                note=row.values.get("note") or "",
                actor=actor,
            )
        except RuleViolation as exc:
            raise RuleViolation(
                f"line {row.line} asks for more of {item.code} than the shelf holds",
                line=row.line,
                code=item.code,
                reason=str(exc),
            ) from exc
        issued.append(
            SheetLine(
                line=row.line,
                code=item.code,
                quantity_milli=quantity,
                worth=change.worth,
            )
        )
    if not issued:
        raise ValidationError("that sheet has nothing on it", path=source)
    return SheetIssue(lines=tuple(issued), dry_run=dry_run)


def _quantity(raw: str, *, line: int) -> int:
    """A quantity off a sheet, in thousandths, refusing anything that is not a number."""
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValidationError("that quantity is not a number", line=line, given=raw) from exc
    if value <= 0:
        raise ValidationError("a sheet line has to issue something", line=line, given=raw)
    return round(value * UNIT_STEP)


def merge_items(
    connection: sqlite3.Connection,
    clock: Clock,
    keep_id: str,
    gone_id: str,
    *,
    on: date,
    reason: str,
    actor: str,
) -> ItemMerge:
    """Fold one line into another: the same fender entered twice, and now two counts of it.

    The shelf keeps one line, the movements of the other move across so the history still adds up,
    and the line that goes is retired with the reason on it. What it held is added to the count that
    stays, because the two counts were always the same fenders.
    """
    if keep_id == gone_id:
        raise ValidationError("a line cannot be merged into itself", item=keep_id)
    items = StoreItemRepository(connection, clock)
    kept = items.get(keep_id)
    gone = items.get(gone_id)
    if kept.retired or gone.retired:
        raise ConflictError(
            "a retired line cannot be merged", code=kept.code if kept.retired else gone.code
        )
    clean = reason.strip()
    if not clean:
        raise ValidationError("a merge needs to say why the two were the same thing")
    with transaction(connection):
        moved = connection.execute(
            "UPDATE store_movements SET item_id = ? WHERE item_id = ?", (kept.id, gone.id)
        ).rowcount
        connection.execute(
            "UPDATE store_items SET on_hand_milli = ?, updated_at = ? WHERE id = ?",
            (kept.on_hand_milli + gone.on_hand_milli, clock.now().isoformat(), kept.id),
        )
        connection.execute(
            "UPDATE store_items SET on_hand_milli = 0, updated_at = ? WHERE id = ?",
            (clock.now().isoformat(), gone.id),
        )
        retired = items.retire(
            gone.id, on=on, reason=f"merged into {kept.code}: {clean}", actor=actor
        )
        merged = items.get(kept.id)
    return ItemMerge(kept=merged, gone=retired, moved_movements=moved)
