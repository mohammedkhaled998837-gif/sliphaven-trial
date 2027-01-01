"""The fuel dock: the tanks, what is in them, and what the litre made."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.fuel import (
    LITRE_STEP,
    charge_fuel_to_invoice,
    deliver_fuel,
    dip_fuel,
    lose_fuel,
    sell_fuel,
)
from sliphaven.money import Money
from sliphaven.spec.entities import FuelMovement, FuelTank
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.fuel import FuelMovementRepository, FuelTankRepository


@click.group()
def fuel() -> None:
    """Diesel, petrol and two-stroke: what is in the tank and what went out of it."""


def register(root: click.Group) -> None:
    root.add_command(fuel)
    invoices = root.commands.get("invoice")
    if not isinstance(invoices, click.Group):
        raise RuntimeError("the invoice group has to be registered before the fuel charge")
    invoices.add_command(charge_fuel)


def _tank_payload(tank: FuelTank) -> dict[str, object]:
    return {
        "id": tank.id,
        "code": tank.code,
        "grade": tank.grade,
        "litres": tank.litres,
        "capacity": tank.capacity,
        "room": tank.room_milli / LITRE_STEP,
        "cost_cents_per_litre": tank.cost_cents_per_litre,
        "price_cents_per_litre": tank.price_cents_per_litre,
        "worth_cents": tank.worth.cents,
        "retail_cents": tank.retail.cents,
        "margin_cents": tank.retail.cents - tank.worth.cents,
    }


def _movement_payload(movement: FuelMovement) -> dict[str, object]:
    return {
        "id": movement.id,
        "tank": movement.tank_id,
        "on": movement.moved_on.isoformat(),
        "kind": movement.kind,
        "litres": movement.litres,
        "price_cents_per_litre": movement.price_cents_per_litre,
        "cost_cents_per_litre": movement.cost_cents_per_litre,
        "taken_cents": movement.taken.cents,
        "contract": movement.contract_id,
        "berth": movement.berth_id,
        "note": movement.note or None,
    }


@fuel.group("tank")
def tank() -> None:
    """The tanks on the dock."""


@tank.command("add")
@click.option("--code", required=True, help="The code painted on the tank.")
@click.option("--grade", required=True, type=click.Choice(["diesel", "petrol", "two_stroke"]))
@click.option("--capacity", required=True, type=float, help="How many litres it holds.")
@click.option("--cost", default="0", type=MoneyParam(), help="What a litre cost to buy.")
@click.option(
    "--price", "pump_price", default="0", type=MoneyParam(), help="What a litre sells for."
)
@click.pass_obj
def tank_add(
    context: AppContext,
    code: str,
    grade: str,
    capacity: float,
    cost: Money,
    pump_price: Money,
) -> None:
    """Put a tank on the dock with nothing in it yet."""
    added = FuelTankRepository(context.connection, context.clock).create(
        code=code,
        grade=grade,
        capacity_milli=round(capacity * LITRE_STEP),
        cost_cents_per_litre=cost.cents,
        price_cents_per_litre=pump_price.cents,
        actor=context.require_actor(),
    )
    context.emit(
        _tank_payload(added),
        f"{added.code} holds {added.capacity:g} litres of {added.grade.replace('_', ' ')}",
    )


@tank.command("list")
@click.pass_obj
def tank_list(context: AppContext) -> None:
    """Every tank with what is in it, what it is worth and what the litre makes."""
    found = FuelTankRepository(context.connection, context.clock).list_all()
    body = (
        table(
            ["code", "grade", "in the tank", "cost", "price", "worth", "margin"],
            [
                [
                    line.code,
                    line.grade.replace("_", " "),
                    f"{line.litres:g} / {line.capacity:g} L",
                    str(Money(line.cost_cents_per_litre)),
                    str(Money(line.price_cents_per_litre)),
                    str(line.worth),
                    str(Money(line.retail.cents - line.worth.cents)),
                ]
                for line in found
            ],
        )
        if found
        else "the dock has no tanks"
    )
    context.emit({"tanks": [_tank_payload(line) for line in found], "count": len(found)}, body)


@fuel.command("price")
@click.argument("tank_ref")
@click.option("--cost", default=None, type=MoneyParam(), help="What a litre costs now.")
@click.option(
    "--price", "pump_price", default=None, type=MoneyParam(), help="What it sells for now."
)
@click.pass_obj
def price(context: AppContext, tank_ref: str, cost: Money | None, pump_price: Money | None) -> None:
    """Move the cost or the pump price, which is the whole of the fuel margin."""
    repository = FuelTankRepository(context.connection, context.clock)
    line = repository.resolve(tank_ref)
    if cost is None and pump_price is None:
        raise click.UsageError("pass --cost, --price, or both")
    changed = repository.set_prices(
        line.id,
        cost_cents_per_litre=None if cost is None else cost.cents,
        price_cents_per_litre=None if pump_price is None else pump_price.cents,
        actor=context.require_actor(),
    )
    context.emit(
        _tank_payload(changed),
        f"{changed.code}: cost {Money(changed.cost_cents_per_litre)}, "
        f"sells at {Money(changed.price_cents_per_litre)}",
    )


@fuel.command("deliver")
@click.argument("tank_ref")
@click.option("--litres", required=True, type=float)
@click.option("--cost", default=None, type=MoneyParam(), help="What a litre cost this time.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="The delivery note, in a line.")
@click.pass_obj
def deliver(
    context: AppContext,
    tank_ref: str,
    litres: float,
    cost: Money | None,
    moved_on: date | None,
    note: str,
) -> None:
    """Put fuel in a tank from the road tanker, at what it cost this time."""
    repository = FuelTankRepository(context.connection, context.clock)
    change = deliver_fuel(
        context.connection,
        context.clock,
        repository.resolve(tank_ref).id,
        on=moved_on or context.clock.today(),
        litres_milli=round(litres * LITRE_STEP),
        cost_cents_per_litre=None if cost is None else cost.cents,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_tank_payload(change.tank),
            "movement": _movement_payload(change.movement),
            "was_litres": change.was_milli / LITRE_STEP,
        },
        f"{litres:g} litres of {change.tank.grade.replace('_', ' ')} in; "
        f"{change.now_litres:g} in the tank",
    )


@fuel.command("sell")
@click.argument("tank_ref")
@click.option("--litres", required=True, type=float)
@click.option("--price", "pump_price", default=None, type=MoneyParam(), help="What it went for.")
@click.option("--contract", "contract_ref", default=None)
@click.option("--berth", "berth_ref", default=None)
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="What the sale was for.")
@click.pass_obj
def sell(
    context: AppContext,
    tank_ref: str,
    litres: float,
    pump_price: Money | None,
    contract_ref: str | None,
    berth_ref: str | None,
    moved_on: date | None,
    note: str,
) -> None:
    """Sell fuel off the dock, refusing to sell what the tank has not got."""
    repository = FuelTankRepository(context.connection, context.clock)
    contract_id = (
        None
        if contract_ref is None
        else ContractRepository(context.connection, context.clock).get(contract_ref).id
    )
    berth_id = (
        None
        if berth_ref is None
        else resolve.berth(context.connection, context.clock, berth_ref).id
    )
    change = sell_fuel(
        context.connection,
        context.clock,
        repository.resolve(tank_ref).id,
        on=moved_on or context.clock.today(),
        litres_milli=round(litres * LITRE_STEP),
        price_cents_per_litre=None if pump_price is None else pump_price.cents,
        contract_id=contract_id,
        berth_id=berth_id,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_tank_payload(change.tank),
            "movement": _movement_payload(change.movement),
            "taken_cents": change.taken.cents,
            "margin_cents": change.margin.cents,
        },
        f"{litres:g} litres sold for {change.taken}, {change.margin} of it margin; "
        f"{change.now_litres:g} left in the tank",
    )


@fuel.command("dip")
@click.argument("tank_ref")
@click.option("--litres", required=True, type=float, help="What the dipstick says is in it.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="Who dipped it, and when.")
@click.pass_obj
def dip(
    context: AppContext, tank_ref: str, litres: float, moved_on: date | None, note: str
) -> None:
    """Write what the dipstick says, and record the difference the dip found.

    A gauge that drifts is the difference between a tank that is making money and a tank that is
    losing it, and the only way to know which is to put a stick in it and write the figure down.
    """
    repository = FuelTankRepository(context.connection, context.clock)
    line = repository.resolve(tank_ref)
    change = dip_fuel(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        litres_milli=round(litres * LITRE_STEP),
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_tank_payload(change.tank),
            "movement": _movement_payload(change.movement),
            "was_litres": change.was_milli / LITRE_STEP,
            "difference": (change.tank.on_hand_milli - change.was_milli) / LITRE_STEP,
        },
        f"{line.code} dipped at {litres:g} litres: "
        f"{(change.tank.on_hand_milli - change.was_milli) / LITRE_STEP:+g} against the gauge",
    )


@fuel.command("loss")
@click.argument("tank_ref")
@click.option("--litres", required=True, type=float)
@click.option("--reason", required=True, help="What happened to it.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def loss(
    context: AppContext, tank_ref: str, litres: float, reason: str, moved_on: date | None
) -> None:
    """Write off fuel that went on the ground, with the reason on the movement."""
    repository = FuelTankRepository(context.connection, context.clock)
    line = repository.resolve(tank_ref)
    change = lose_fuel(
        context.connection,
        context.clock,
        line.id,
        on=moved_on or context.clock.today(),
        litres_milli=round(litres * LITRE_STEP),
        reason=reason,
        actor=context.require_actor(),
    )
    context.emit(
        {
            **_tank_payload(change.tank),
            "movement": _movement_payload(change.movement),
            "worth_cents": change.movement.taken.cents,
        },
        f"{litres:g} litres of {line.grade.replace('_', ' ')} lost, "
        f"{change.movement.taken} of fuel gone",
    )


@fuel.command("history")
@click.argument("tank_ref")
@click.pass_obj
def history(context: AppContext, tank_ref: str) -> None:
    """Every movement on one tank, oldest first."""
    line = FuelTankRepository(context.connection, context.clock).resolve(tank_ref)
    found = FuelMovementRepository(context.connection, context.clock).for_tank(line.id)
    body = (
        table(
            ["on", "kind", "litres", "price", "taken", "note"],
            [
                [
                    movement.moved_on.isoformat(),
                    movement.kind,
                    f"{movement.litres:g}",
                    str(Money(movement.price_cents_per_litre)),
                    str(movement.taken),
                    movement.note or "-",
                ]
                for movement in found
            ],
        )
        if found
        else f"nothing has moved in {line.code}"
    )
    context.emit(
        {"tank": line.id, "code": line.code, "movements": [_movement_payload(m) for m in found]},
        body,
    )


@click.command("charge-fuel")
@click.argument("invoice")
@click.argument("tank_ref")
@click.option("--litres", required=True, type=float)
@click.option("--price", "pump_price", default=None, type=MoneyParam(), help="What it went for.")
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="What the sale was for.")
@click.pass_obj
def charge_fuel(
    context: AppContext,
    invoice: str,
    tank_ref: str,
    litres: float,
    pump_price: Money | None,
    moved_on: date | None,
    note: str,
) -> None:
    """Sell fuel to a boat and put what it took on the invoice that boat is billed on.

    A sale on a berth holder's account is money owed rather than money in the drawer, so the two
    halves go together: fuel out of the tank with nothing on the bill is a tank that will not add up
    at the next dip.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    line = FuelTankRepository(context.connection, context.clock).resolve(tank_ref)
    done = charge_fuel_to_invoice(
        context.connection,
        context.clock,
        record.id,
        line.id,
        on=moved_on or context.clock.today(),
        litres_milli=round(litres * LITRE_STEP),
        price_cents_per_litre=None if pump_price is None else pump_price.cents,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": done.added.invoice.number,
            "tank": done.change.tank.code,
            "litres": litres,
            "taken_cents": done.taken.cents,
            "margin_cents": done.margin.cents,
            "total_cents": done.added.invoice.total.cents,
            "outstanding_cents": done.added.invoice.outstanding.cents,
            "left_litres": done.change.now_litres,
        },
        f"{litres:g} litres onto {done.added.invoice.number} for {done.taken}; "
        f"{done.change.now_litres:g} left in the tank",
    )
