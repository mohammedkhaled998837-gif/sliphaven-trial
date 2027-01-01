"""The fuel dock: the tanks, what is in them, and every movement that changed it."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.spec.entities import FuelMovement, FuelTank
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_text,
    require_actor,
    text,
    update_row,
)

_TANK_COLUMNS = (
    "id, code, grade, capacity_milli, on_hand_milli, cost_cents_per_litre,"
    " price_cents_per_litre, created_at, updated_at"
)

_MOVE_COLUMNS = (
    "id, tank_id, moved_on, kind, quantity_milli, price_cents_per_litre,"
    " cost_cents_per_litre, contract_id, berth_id, note, created_at, drift_milli"
)

#: The grades a marina pump sells, and nothing else.
GRADES = ("diesel", "petrol", "two_stroke")


def _to_tank(row: sqlite3.Row) -> FuelTank:
    return FuelTank(
        id=text(row, "id"),
        code=text(row, "code"),
        grade=text(row, "grade"),
        capacity_milli=integer(row, "capacity_milli"),
        on_hand_milli=integer(row, "on_hand_milli"),
        cost_cents_per_litre=integer(row, "cost_cents_per_litre"),
        price_cents_per_litre=integer(row, "price_cents_per_litre"),
        created_at=text(row, "created_at"),
        updated_at=text(row, "updated_at"),
    )


def _to_movement(row: sqlite3.Row) -> FuelMovement:
    return FuelMovement(
        id=text(row, "id"),
        tank_id=text(row, "tank_id"),
        moved_on=date.fromisoformat(text(row, "moved_on")),
        kind=text(row, "kind"),
        quantity_milli=integer(row, "quantity_milli"),
        price_cents_per_litre=integer(row, "price_cents_per_litre"),
        cost_cents_per_litre=integer(row, "cost_cents_per_litre"),
        contract_id=opt_text(row, "contract_id"),
        berth_id=opt_text(row, "berth_id"),
        note=opt_text(row, "note") or "",
        created_at=text(row, "created_at"),
        drift_milli=None if row["drift_milli"] is None else int(row["drift_milli"]),
    )


class FuelTankRepository(Audited):
    def create(
        self,
        *,
        code: str,
        grade: str,
        capacity_milli: int,
        cost_cents_per_litre: int,
        price_cents_per_litre: int,
        actor: str,
    ) -> FuelTank:
        """Put a tank on the dock with nothing in it yet."""
        actor = require_actor(actor)
        clean = code.strip().upper()
        if not clean:
            raise ValidationError("a tank needs a code")
        if grade not in GRADES:
            raise ValidationError("that is not a grade the pump sells", given=grade)
        if capacity_milli <= 0:
            raise ValidationError("a tank holds something", given=capacity_milli)
        if cost_cents_per_litre < 0 or price_cents_per_litre < 0:
            raise ValidationError("fuel cannot cost less than nothing")
        if self.by_code(clean) is not None:
            raise ConflictError("that tank code is already on the dock", code=clean)
        now = self._clock.now().isoformat()
        tank = FuelTank(
            id=new_id("tnk", now=self._clock.now()),
            code=clean,
            grade=grade,
            capacity_milli=capacity_milli,
            on_hand_milli=0,
            cost_cents_per_litre=cost_cents_per_litre,
            price_cents_per_litre=price_cents_per_litre,
            created_at=now,
            updated_at=now,
        )
        self._connection.execute(
            "INSERT INTO fuel_tanks (id, code, grade, capacity_milli, on_hand_milli,"
            " cost_cents_per_litre, price_cents_per_litre, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                tank.id,
                tank.code,
                tank.grade,
                tank.capacity_milli,
                tank.on_hand_milli,
                tank.cost_cents_per_litre,
                tank.price_cents_per_litre,
                tank.created_at,
                tank.updated_at,
            ),
        )
        self.audit("fuel.tank", "fuel_tank", tank.id, {"code": tank.code}, actor=actor)
        return tank

    def get(self, tank_id: str) -> FuelTank:
        row = self._row(f"SELECT {_TANK_COLUMNS} FROM fuel_tanks WHERE id = ?", (tank_id,))
        if row is None:
            raise NotFoundError("no tank with that id", tank=tank_id)
        return _to_tank(row)

    def by_code(self, code: str) -> FuelTank | None:
        row = self._row(
            f"SELECT {_TANK_COLUMNS} FROM fuel_tanks WHERE code = ?", (code.strip().upper(),)
        )
        return _to_tank(row) if row is not None else None

    def resolve(self, reference: str) -> FuelTank:
        """A tank by id or by the code painted on it."""
        found = self.by_code(reference)
        if found is not None:
            return found
        return self.get(reference)

    def list_all(self) -> list[FuelTank]:
        rows = self._rows(f"SELECT {_TANK_COLUMNS} FROM fuel_tanks ORDER BY code")
        return [_to_tank(row) for row in rows]

    def set_prices(
        self,
        tank_id: str,
        *,
        cost_cents_per_litre: int | None,
        price_cents_per_litre: int | None,
        actor: str,
    ) -> FuelTank:
        """Move the cost or the pump price, which is the whole of the fuel margin."""
        actor = require_actor(actor)
        tank = self.get(tank_id)
        values: dict[str, object] = {"updated_at": self._clock.now().isoformat()}
        if cost_cents_per_litre is not None:
            if cost_cents_per_litre < 0:
                raise ValidationError("fuel cannot cost less than nothing")
            values["cost_cents_per_litre"] = cost_cents_per_litre
        if price_cents_per_litre is not None:
            if price_cents_per_litre < 0:
                raise ValidationError("fuel cannot sell for less than nothing")
            values["price_cents_per_litre"] = price_cents_per_litre
        if len(values) == 1:
            return tank
        update_row(self._connection, "fuel_tanks", key={"id": tank_id}, values=values)
        self.audit(
            "fuel.price",
            "fuel_tank",
            tank_id,
            {
                "code": tank.code,
                "cost_cents": cost_cents_per_litre,
                "price_cents": price_cents_per_litre,
            },
            actor=actor,
        )
        return self.get(tank_id)

    def set_on_hand(self, tank_id: str, on_hand_milli: int) -> None:
        """Write what the tank holds after a movement; the caller has already checked the bounds."""
        update_row(
            self._connection,
            "fuel_tanks",
            key={"id": tank_id},
            values={"on_hand_milli": on_hand_milli, "updated_at": self._clock.now().isoformat()},
        )


class FuelMovementRepository(Audited):
    def record(
        self,
        *,
        tank_id: str,
        moved_on: date,
        kind: str,
        quantity_milli: int,
        price_cents_per_litre: int,
        cost_cents_per_litre: int,
        contract_id: str | None,
        berth_id: str | None,
        note: str,
        actor: str,
        drift_milli: int | None = None,
    ) -> FuelMovement:
        """One change to a tank, with the price it happened at."""
        actor = require_actor(actor)
        if kind not in ("delivery", "sale", "dip", "loss"):
            raise ValidationError("that is not a fuel movement", given=kind)
        if quantity_milli <= 0:
            raise ValidationError("a movement has to move something", given=quantity_milli)
        movement = FuelMovement(
            id=new_id("fue", now=self._clock.now()),
            tank_id=tank_id,
            moved_on=moved_on,
            kind=kind,
            quantity_milli=quantity_milli,
            price_cents_per_litre=price_cents_per_litre,
            cost_cents_per_litre=cost_cents_per_litre,
            contract_id=contract_id,
            berth_id=berth_id,
            note=note.strip(),
            created_at=self._clock.now().isoformat(),
            drift_milli=drift_milli,
        )
        self._connection.execute(
            "INSERT INTO fuel_movements (id, tank_id, moved_on, kind, quantity_milli,"
            " price_cents_per_litre, cost_cents_per_litre, contract_id, berth_id, note,"
            " created_at, drift_milli) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                movement.id,
                movement.tank_id,
                movement.moved_on.isoformat(),
                movement.kind,
                movement.quantity_milli,
                movement.price_cents_per_litre,
                movement.cost_cents_per_litre,
                movement.contract_id,
                movement.berth_id,
                movement.note or None,
                movement.created_at,
                movement.drift_milli,
            ),
        )
        return movement

    def for_tank(self, tank_id: str) -> list[FuelMovement]:
        rows = self._rows(
            f"SELECT {_MOVE_COLUMNS} FROM fuel_movements WHERE tank_id = ?"
            " ORDER BY moved_on, created_at",
            (tank_id,),
        )
        return [_to_movement(row) for row in rows]

    def between(self, start: date, end: date) -> list[FuelMovement]:
        from sliphaven.periods import DateRange
        from sliphaven.store.money_days import movements

        rows = movements(
            self._connection,
            "SELECT * FROM fuel_moves ORDER BY moved_on, created_at",
            DateRange(start, end),
        )
        return [_to_movement(row) for row in rows]

    def sales_for_contract(self, contract_id: str) -> list[FuelMovement]:
        rows = self._rows(
            f"SELECT {_MOVE_COLUMNS} FROM fuel_movements WHERE contract_id = ?"
            " ORDER BY moved_on, created_at",
            (contract_id,),
        )
        return [_to_movement(row) for row in rows]
