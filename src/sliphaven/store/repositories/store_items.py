"""The yard's shelf: what is in stock, and every movement that changed the count."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.money import Money
from sliphaven.spec.entities import StoreItem, StoreMovement
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    text,
    update_row,
)

_ITEM_COLUMNS = (
    "id, code, name, unit, on_hand_milli, reorder_milli, unit_cost_cents,"
    " retired_on, retire_reason, created_at, updated_at"
)

_MOVE_COLUMNS = (
    "id, item_id, moved_on, kind, quantity_milli, contract_id, berth_id,"
    " unit_cost_cents, note, created_at"
)


def _to_item(row: sqlite3.Row) -> StoreItem:
    return StoreItem(
        id=text(row, "id"),
        code=text(row, "code"),
        name=text(row, "name"),
        unit=text(row, "unit"),
        on_hand_milli=integer(row, "on_hand_milli"),
        reorder_milli=integer(row, "reorder_milli"),
        unit_cost=Money(integer(row, "unit_cost_cents")),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
        retired_on=_opt_day(row, "retired_on"),
        retire_reason=opt_text(row, "retire_reason") or "",
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    """A stored day, or nothing when the column has never been written."""
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


def _to_movement(row: sqlite3.Row) -> StoreMovement:
    return StoreMovement(
        id=text(row, "id"),
        item_id=text(row, "item_id"),
        moved_on=date.fromisoformat(text(row, "moved_on")),
        kind=text(row, "kind"),
        quantity_milli=integer(row, "quantity_milli"),
        contract_id=opt_text(row, "contract_id"),
        berth_id=opt_text(row, "berth_id"),
        unit_cost=Money(integer(row, "unit_cost_cents")),
        note=opt_text(row, "note") or "",
        created_at=text(row, "created_at"),
    )


class StoreItemRepository(Audited):
    def create(
        self,
        *,
        code: str,
        name: str,
        unit: str,
        reorder_milli: int,
        unit_cost: Money,
        actor: str,
    ) -> StoreItem:
        """Put a new line on the shelf with nothing in stock yet."""
        actor = require_actor(actor)
        clean_code = code.strip().upper()
        clean_name = name.strip()
        if len(clean_code) < 2 or len(clean_name) < 2:
            raise ValidationError("an item needs a code and a name", given=f"{code!r}/{name!r}")
        if reorder_milli < 0:
            raise ValidationError("a reorder level cannot be negative", given=reorder_milli)
        if unit_cost.is_negative:
            raise ValidationError("an item cannot cost less than nothing", given=str(unit_cost))
        if self.by_code(clean_code) is not None:
            raise ConflictError("that code is already on the shelf", code=clean_code)
        now = self._clock.now().isoformat()
        item = StoreItem(
            id=new_id("itm", now=self._clock.now()),
            code=clean_code,
            name=clean_name,
            unit=unit.strip() or "each",
            on_hand_milli=0,
            reorder_milli=reorder_milli,
            unit_cost=unit_cost,
            created_at=now,
            updated_at=now,
        )
        self._connection.execute(
            "INSERT INTO store_items (id, code, name, unit, on_hand_milli, reorder_milli,"
            " unit_cost_cents, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                item.id,
                item.code,
                item.name,
                item.unit,
                item.on_hand_milli,
                item.reorder_milli,
                item.unit_cost.cents,
                item.created_at,
                item.updated_at,
            ),
        )
        self.audit("store.item", "store_item", item.id, {"code": item.code}, actor=actor)
        return item

    def get(self, item_id: str) -> StoreItem:
        row = self._row(f"SELECT {_ITEM_COLUMNS} FROM store_items WHERE id = ?", (item_id,))
        if row is None:
            raise NotFoundError("no item with that id", item=item_id)
        return _to_item(row)

    def by_code(self, code: str) -> StoreItem | None:
        row = self._row(
            f"SELECT {_ITEM_COLUMNS} FROM store_items WHERE code = ?", (code.strip().upper(),)
        )
        return _to_item(row) if row is not None else None

    def resolve(self, reference: str) -> StoreItem:
        """An item by id or by the code written on the shelf label."""
        found = self.by_code(reference)
        if found is not None:
            return found
        return self.get(reference)

    def list_all(self, *, include_retired: bool = False) -> list[StoreItem]:
        """Every line still stocked, or every line the yard has ever had."""
        where = "" if include_retired else " WHERE retired_on IS NULL"
        rows = self._rows(f"SELECT {_ITEM_COLUMNS} FROM store_items{where} ORDER BY code")
        return [_to_item(row) for row in rows]

    def below_reorder(self) -> list[StoreItem]:
        """The lines that have to be bought before somebody needs them."""
        rows = self._rows(
            f"SELECT {_ITEM_COLUMNS} FROM store_items"
            " WHERE on_hand_milli <= reorder_milli AND retired_on IS NULL ORDER BY code"
        )
        return [_to_item(row) for row in rows]

    def retire(self, item_id: str, *, on: date, reason: str, actor: str) -> StoreItem:
        """Stop stocking a line without taking its movements with it."""
        actor = require_actor(actor)
        item = self.get(item_id)
        clean = reason.strip()
        if not clean:
            raise ValidationError("retiring a line needs the reason it is going")
        if item.retired:
            raise ConflictError("that line is already retired", code=item.code)
        if item.on_hand_milli > 0:
            raise ConflictError(
                "there is still stock on the shelf; issue or write it off first",
                code=item.code,
                on_hand_milli=item.on_hand_milli,
            )
        update_row(
            self._connection,
            "store_items",
            key={"id": item_id},
            values={
                "retired_on": on.isoformat(),
                "retire_reason": clean,
                "updated_at": self._clock.now().isoformat(),
            },
        )
        self.audit(
            "store.retire",
            "store_item",
            item_id,
            {"code": item.code, "reason": clean},
            actor=actor,
        )
        return self.get(item_id)

    def set_price(self, item_id: str, unit_cost: Money, *, actor: str) -> StoreItem:
        """Re-price a line when the yard's supplier moves, without touching what is on the shelf."""
        actor = require_actor(actor)
        item = self.get(item_id)
        if unit_cost.is_negative:
            raise ValidationError("an item cannot cost less than nothing", given=str(unit_cost))
        if unit_cost == item.unit_cost:
            return item
        update_row(
            self._connection,
            "store_items",
            key={"id": item_id},
            values={
                "unit_cost_cents": unit_cost.cents,
                "updated_at": self._clock.now().isoformat(),
            },
        )
        self.audit(
            "store.price",
            "store_item",
            item_id,
            {"code": item.code, "was_cents": item.unit_cost.cents, "now_cents": unit_cost.cents},
            actor=actor,
        )
        return self.get(item_id)

    def set_level(self, item_id: str, level_milli: int, *, actor: str) -> StoreItem:
        """Move the level a line is bought again at, which is a decision and not a count."""
        actor = require_actor(actor)
        item = self.get(item_id)
        if level_milli < 0:
            raise ValidationError("a reorder level cannot be negative", given=level_milli)
        if level_milli == item.reorder_milli:
            return item
        update_row(
            self._connection,
            "store_items",
            key={"id": item_id},
            values={"reorder_milli": level_milli, "updated_at": self._clock.now().isoformat()},
        )
        self.audit(
            "store.level",
            "store_item",
            item_id,
            {"code": item.code, "was": item.reorder_milli, "now": level_milli},
            actor=actor,
        )
        return self.get(item_id)


class SubstituteRepository(Audited):
    """Which line the yard hands out when the one asked for is not on the shelf."""

    def add(
        self,
        *,
        item_id: str,
        substitute_id: str,
        note: str,
        actor: str,
    ) -> None:
        """Say that one line stands in for another, with which way round it is safe."""
        actor = require_actor(actor)
        if item_id == substitute_id:
            raise ValidationError("a line cannot stand in for itself", item=item_id)
        items = StoreItemRepository(self._connection, self._clock)
        items.get(item_id)
        items.get(substitute_id)
        if self._exists(item_id, substitute_id):
            raise ConflictError("that line already has that substitute", item=item_id)
        self._connection.execute(
            "INSERT INTO store_substitutes (item_id, substitute_id, note, created_at)"
            " VALUES (?, ?, ?, ?)",
            (item_id, substitute_id, note.strip() or None, self._clock.now().isoformat()),
        )
        self.audit(
            "store.substitute",
            "store_item",
            item_id,
            {"substitute": substitute_id, "note": note.strip()},
            actor=actor,
        )

    def remove(self, *, item_id: str, substitute_id: str, actor: str) -> None:
        """Take a substitute off a line, because the yard stopped handing that one over."""
        actor = require_actor(actor)
        if not self._exists(item_id, substitute_id):
            raise NotFoundError(
                "that line does not stand in for that one", item=item_id, other=substitute_id
            )
        self._connection.execute(
            "DELETE FROM store_substitutes WHERE item_id = ? AND substitute_id = ?",
            (item_id, substitute_id),
        )
        self.audit(
            "store.substitute_removed",
            "store_item",
            item_id,
            {"substitute": substitute_id},
            actor=actor,
        )

    def for_item(self, item_id: str) -> list[tuple[StoreItem, str]]:
        """Every line that stands in for this one, with what the yard said about it."""
        rows = self._rows(
            "SELECT s.id AS id, s.code AS code, s.name AS name, s.unit AS unit,"
            " s.on_hand_milli AS on_hand_milli, s.reorder_milli AS reorder_milli,"
            " s.unit_cost_cents AS unit_cost_cents, s.retired_on AS retired_on,"
            " s.retire_reason AS retire_reason, s.created_at AS created_at,"
            " s.updated_at AS updated_at, sub.note AS note"
            " FROM store_substitutes sub JOIN store_items s ON s.id = sub.substitute_id"
            " WHERE sub.item_id = ? ORDER BY s.code",
            (item_id,),
        )
        return [(_to_item(row), opt_text(row, "note") or "") for row in rows]

    def in_stock_for(self, item_id: str) -> list[tuple[StoreItem, str]]:
        """The substitutes that are actually on the shelf, which is the useful half of the list."""
        return [
            (item, note)
            for item, note in self.for_item(item_id)
            if not item.retired and item.on_hand_milli > 0
        ]

    def _exists(self, item_id: str, substitute_id: str) -> bool:
        row = self._row(
            "SELECT 1 AS found FROM store_substitutes WHERE item_id = ? AND substitute_id = ?",
            (item_id, substitute_id),
        )
        return row is not None


class StoreMovementRepository(Audited):
    def record(
        self,
        *,
        item_id: str,
        moved_on: date,
        kind: str,
        quantity_milli: int,
        unit_cost: Money,
        contract_id: str | None,
        berth_id: str | None,
        note: str,
        actor: str,
    ) -> StoreMovement:
        """One change to the shelf, with the count it moves and the reason for it."""
        actor = require_actor(actor)
        if kind not in ("received", "issued", "written_off", "counted"):
            raise ValidationError("that is not a store movement", given=kind)
        if quantity_milli <= 0:
            raise ValidationError("a movement has to move something", given=quantity_milli)
        movement = StoreMovement(
            id=new_id("mov", now=self._clock.now()),
            item_id=item_id,
            moved_on=moved_on,
            kind=kind,
            quantity_milli=quantity_milli,
            contract_id=contract_id,
            berth_id=berth_id,
            unit_cost=unit_cost,
            note=note.strip(),
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO store_movements (id, item_id, moved_on, kind, quantity_milli,"
            " contract_id, berth_id, unit_cost_cents, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                movement.id,
                movement.item_id,
                movement.moved_on.isoformat(),
                movement.kind,
                movement.quantity_milli,
                movement.contract_id,
                movement.berth_id,
                movement.unit_cost.cents,
                movement.note or None,
                movement.created_at,
            ),
        )
        return movement

    def for_item(self, item_id: str) -> list[StoreMovement]:
        rows = self._rows(
            f"SELECT {_MOVE_COLUMNS} FROM store_movements WHERE item_id = ?"
            " ORDER BY moved_on, created_at",
            (item_id,),
        )
        return [_to_movement(row) for row in rows]

    def between(self, start: date, end: date) -> list[StoreMovement]:
        from sliphaven.periods import DateRange
        from sliphaven.store.money_days import movements

        rows = movements(
            self._connection,
            "SELECT * FROM store_moves ORDER BY moved_on, created_at",
            DateRange(start, end),
        )
        return [_to_movement(row) for row in rows]

    def for_contract(self, contract_id: str) -> list[StoreMovement]:
        rows = self._rows(
            f"SELECT {_MOVE_COLUMNS} FROM store_movements WHERE contract_id = ?"
            " ORDER BY moved_on, created_at",
            (contract_id,),
        )
        return [_to_movement(row) for row in rows]
