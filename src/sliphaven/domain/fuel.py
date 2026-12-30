"""The fuel dock: what comes into a tank, what goes out of it, and what the litre made.

A marina pump makes its money on the difference between what the litre cost when the tank was
filled and what it is sold for, and both of those move without anybody writing them down: the
supplier's price goes up with the market, and the pump price is set by the marina across the road.
So the tank carries both figures and every movement carries the price it happened at.

What the yard cannot do is sell fuel it does not have. A sale that would take the tank below empty
is refused rather than recorded as a minus, because a negative tank is a dip nobody has taken and a
sale somebody forgot to write down.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.invoicing.charges import AddedCharge, add_charge
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import FuelMovement, FuelTank
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.fuel import FuelMovementRepository, FuelTankRepository
from sliphaven.store.repositories.invoices import InvoiceRepository

#: Fuel is kept in thousandths of a litre, so a pump can sell 43.7 litres.
LITRE_STEP = 1000


@dataclass(frozen=True, slots=True)
class FuelChange:
    """What a movement did to a tank, and what it was worth."""

    tank: FuelTank
    movement: FuelMovement
    was_milli: int

    @property
    def litres(self) -> float:
        return self.movement.litres

    @property
    def now_litres(self) -> float:
        return self.tank.litres

    @property
    def taken(self) -> Money:
        """What the movement was worth at the price on it."""
        return self.movement.taken

    @property
    def margin(self) -> Money:
        """What the litre made on this movement: the sale price less what the fuel cost."""
        if self.movement.kind != "sale":
            return Money(0)
        per_litre = self.movement.price_cents_per_litre - self.movement.cost_cents_per_litre
        return Money(per_litre * self.movement.quantity_milli // LITRE_STEP)


def deliver_fuel(
    connection: sqlite3.Connection,
    clock: Clock,
    tank_id: str,
    *,
    on: date,
    litres_milli: int,
    cost_cents_per_litre: int | None,
    note: str,
    actor: str,
) -> FuelChange:
    """Put fuel in a tank from the road tanker, at what it cost this time."""
    tanks = FuelTankRepository(connection, clock)
    tank = tanks.get(tank_id)
    if litres_milli > tank.room_milli:
        raise RuleViolation(
            "the tank has not got room for that",
            tank=tank.code,
            room_milli=tank.room_milli,
            asked_milli=litres_milli,
        )
    cost = tank.cost_cents_per_litre if cost_cents_per_litre is None else cost_cents_per_litre
    if cost < 0:
        raise ValidationError("fuel cannot cost less than nothing", given=cost)
    with transaction(connection):
        if cost != tank.cost_cents_per_litre:
            tanks.set_prices(
                tank.id, cost_cents_per_litre=cost, price_cents_per_litre=None, actor=actor
            )
        movement = _move(
            connection,
            clock,
            tank,
            on=on,
            kind="delivery",
            litres_milli=litres_milli,
            price=cost,
            cost=cost,
            contract_id=None,
            berth_id=None,
            note=note,
            actor=actor,
            after=tank.on_hand_milli + litres_milli,
        )
        changed = tanks.get(tank.id)
    return FuelChange(tank=changed, movement=movement, was_milli=tank.on_hand_milli)


def sell_fuel(
    connection: sqlite3.Connection,
    clock: Clock,
    tank_id: str,
    *,
    on: date,
    litres_milli: int,
    price_cents_per_litre: int | None,
    contract_id: str | None,
    berth_id: str | None,
    note: str,
    actor: str,
) -> FuelChange:
    """Sell fuel off the dock, refusing to sell what the tank has not got."""
    tanks = FuelTankRepository(connection, clock)
    tank = tanks.get(tank_id)
    if litres_milli > tank.on_hand_milli:
        raise RuleViolation(
            "the tank has not got that much in it",
            tank=tank.code,
            on_hand_milli=tank.on_hand_milli,
            asked_milli=litres_milli,
        )
    if contract_id is not None and berth_id is not None:
        raise ValidationError("a sale goes to a contract or to a berth, not to both")
    price = tank.price_cents_per_litre if price_cents_per_litre is None else price_cents_per_litre
    if price < 0:
        raise ValidationError("fuel cannot sell for less than nothing", given=price)
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            tank,
            on=on,
            kind="sale",
            litres_milli=litres_milli,
            price=price,
            cost=tank.cost_cents_per_litre,
            contract_id=contract_id,
            berth_id=berth_id,
            note=note,
            actor=actor,
            after=tank.on_hand_milli - litres_milli,
        )
        changed = tanks.get(tank.id)
    return FuelChange(tank=changed, movement=movement, was_milli=tank.on_hand_milli)


def dip_fuel(
    connection: sqlite3.Connection,
    clock: Clock,
    tank_id: str,
    *,
    on: date,
    litres_milli: int,
    note: str,
    actor: str,
) -> FuelChange:
    """Write what the dipstick says, and record the difference the dip found."""
    tanks = FuelTankRepository(connection, clock)
    tank = tanks.get(tank_id)
    if litres_milli < 0:
        raise ValidationError("a dip cannot be negative", given=litres_milli)
    if litres_milli > tank.capacity_milli:
        raise RuleViolation("the tank cannot hold that much", tank=tank.code)
    difference = litres_milli - tank.on_hand_milli
    if difference == 0:
        raise ValidationError("the dip matches what the tank said", tank=tank.code)
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            tank,
            on=on,
            kind="dip",
            litres_milli=abs(difference),
            price=tank.price_cents_per_litre,
            cost=tank.cost_cents_per_litre,
            contract_id=None,
            berth_id=None,
            note=f"dipped {'up' if difference > 0 else 'down'}" + (f": {note}" if note else ""),
            actor=actor,
            after=litres_milli,
            drift_milli=difference,
        )
        changed = tanks.get(tank.id)
    return FuelChange(tank=changed, movement=movement, was_milli=tank.on_hand_milli)


def lose_fuel(
    connection: sqlite3.Connection,
    clock: Clock,
    tank_id: str,
    *,
    on: date,
    litres_milli: int,
    reason: str,
    actor: str,
) -> FuelChange:
    """Write off fuel that went on the ground, with the reason on the movement."""
    tanks = FuelTankRepository(connection, clock)
    tank = tanks.get(tank_id)
    if not reason.strip():
        raise ValidationError("a loss needs to say what happened to it")
    if litres_milli > tank.on_hand_milli:
        raise RuleViolation(
            "the tank has not got that much in it",
            tank=tank.code,
            on_hand_milli=tank.on_hand_milli,
        )
    with transaction(connection):
        movement = _move(
            connection,
            clock,
            tank,
            on=on,
            kind="loss",
            litres_milli=litres_milli,
            price=tank.price_cents_per_litre,
            cost=tank.cost_cents_per_litre,
            contract_id=None,
            berth_id=None,
            note=reason,
            actor=actor,
            after=tank.on_hand_milli - litres_milli,
        )
        changed = tanks.get(tank.id)
    return FuelChange(tank=changed, movement=movement, was_milli=tank.on_hand_milli)


def _move(
    connection: sqlite3.Connection,
    clock: Clock,
    tank: FuelTank,
    *,
    on: date,
    kind: str,
    litres_milli: int,
    price: int,
    cost: int,
    contract_id: str | None,
    berth_id: str | None,
    note: str,
    actor: str,
    after: int,
    drift_milli: int | None = None,
) -> FuelMovement:
    """Record the movement and write what the tank holds now."""
    if on > clock.today():
        raise ValidationError("fuel cannot move on a day that has not happened", given=on)
    movement = FuelMovementRepository(connection, clock).record(
        tank_id=tank.id,
        moved_on=on,
        kind=kind,
        quantity_milli=litres_milli,
        price_cents_per_litre=price,
        cost_cents_per_litre=cost,
        contract_id=contract_id,
        berth_id=berth_id,
        note=note,
        actor=actor,
        drift_milli=drift_milli,
    )
    FuelTankRepository(connection, clock).set_on_hand(tank.id, after)
    return movement


@dataclass(frozen=True, slots=True)
class FuelSaleCharge:
    """Fuel off the dock and the money it put on a bill."""

    change: FuelChange
    added: AddedCharge

    @property
    def taken(self) -> Money:
        return self.change.taken

    @property
    def margin(self) -> Money:
        return self.change.margin


def charge_fuel_to_invoice(
    connection: sqlite3.Connection,
    clock: Clock,
    invoice_id: str,
    tank_id: str,
    *,
    on: date,
    litres_milli: int,
    price_cents_per_litre: int | None,
    note: str,
    actor: str,
) -> FuelSaleCharge:
    """Sell fuel to a boat and put what it took on the invoice that boat is billed on.

    A sale on a berth holder's account is money owed rather than money in the drawer, so the two
    halves go together: fuel out of the tank with nothing on the bill is a tank that will not add up
    at the next dip, and a charge for fuel still in the tank is money the marina has not earned.
    """
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    if invoice.subject_kind != "contract":
        raise RuleViolation("fuel goes on a season's bill, not on a stay's", invoice=invoice.number)
    with transaction(connection):
        change = sell_fuel(
            connection,
            clock,
            tank_id,
            on=on,
            litres_milli=litres_milli,
            price_cents_per_litre=price_cents_per_litre,
            contract_id=invoice.subject_id,
            berth_id=None,
            note=note,
            actor=actor,
        )
        added = add_charge(
            connection,
            clock,
            invoice.id,
            kind=ChargeKind.ADJUSTMENT,
            description=(
                f"{change.movement.litres:g} litres of "
                f"{change.tank.grade.replace('_', ' ')} from {change.tank.code}"
            ),
            amount=change.taken,
            on=on,
            actor=actor,
        )
    return FuelSaleCharge(change=change, added=added)
