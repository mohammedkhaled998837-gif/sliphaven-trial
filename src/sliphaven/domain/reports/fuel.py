"""What is in the tanks, and what the pump is making.

Two figures decide whether the fuel dock is worth having: what is sitting in the tanks at what it
cost, and what the litres that went out of them made. The stock report answers the first, the sales
report the second, and both are read off the movements rather than off a total somebody keeps by
hand.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.spec.entities import FuelMovement, FuelTank
from sliphaven.store.repositories.audit import AuditRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.fuel import FuelMovementRepository, FuelTankRepository
from sliphaven.store.repositories.owners import OwnerRepository

#: A window wider than this is a year of pumping, not a question about one month.
LONGEST_WINDOW_DAYS = 400


@dataclass(frozen=True, slots=True)
class TankRow:
    """One tank and what is in it, at cost and at the pump."""

    tank: FuelTank

    @property
    def worth(self) -> Money:
        return self.tank.worth

    @property
    def retail(self) -> Money:
        return self.tank.retail

    @property
    def margin(self) -> Money:
        return Money(self.retail.cents - self.worth.cents)

    @property
    def below_half(self) -> bool:
        """True when the tank is low enough to order a delivery before the weekend."""
        return self.tank.on_hand_milli * 2 < self.tank.capacity_milli


@dataclass(frozen=True, slots=True)
class FuelStock:
    """Every tank, and what the dock is holding in money."""

    rows: tuple[TankRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def litres(self) -> float:
        return sum(row.tank.litres for row in self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def margin(self) -> Money:
        return Money.sum(row.margin for row in self.rows)

    @property
    def low(self) -> tuple[TankRow, ...]:
        return tuple(row for row in self.rows if row.below_half)


@dataclass(frozen=True, slots=True)
class SaleRow:
    """One sale off the dock, and what the litre made on it."""

    movement: FuelMovement
    tank_code: str

    @property
    def taken(self) -> Money:
        return self.movement.taken

    @property
    def margin(self) -> Money:
        per_litre = self.movement.price_cents_per_litre - self.movement.cost_cents_per_litre
        return Money(per_litre * self.movement.quantity_milli // 1000)


@dataclass(frozen=True, slots=True)
class SalesReport:
    """The sales in a window, with what they took and what they made."""

    start: date
    end: date
    rows: tuple[SaleRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def litres(self) -> float:
        return sum(row.movement.litres for row in self.rows)

    @property
    def taken(self) -> Money:
        return Money.sum(row.taken for row in self.rows)

    @property
    def margin(self) -> Money:
        return Money.sum(row.margin for row in self.rows)

    @property
    def to_boats(self) -> int:
        """How many of the sales were written against a contract or a berth."""
        return sum(
            1
            for row in self.rows
            if row.movement.contract_id is not None or row.movement.berth_id is not None
        )


def build_fuel_stock(connection: sqlite3.Connection, clock: Clock) -> FuelStock:
    """What is in the tanks, with the ones to fill before the weekend marked."""
    tanks = FuelTankRepository(connection, clock).list_all()
    return FuelStock(rows=tuple(TankRow(tank=tank) for tank in tanks))


def build_fuel_sales(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> SalesReport:
    """Every sale off the dock in a window, oldest first."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    if (end - start).days > LONGEST_WINDOW_DAYS:
        raise ValidationError(
            "that window is longer than a year of pumping",
            given=(end - start).days,
            longest=LONGEST_WINDOW_DAYS,
        )
    movements = FuelMovementRepository(connection, clock).between(start, end)
    tanks = {tank.id: tank for tank in FuelTankRepository(connection, clock).list_all()}
    rows = tuple(
        SaleRow(
            movement=movement,
            tank_code=tanks[movement.tank_id].code if movement.tank_id in tanks else "",
        )
        for movement in movements
        if movement.kind == "sale"
    )
    return SalesReport(start=start, end=end, rows=rows)


@dataclass(frozen=True, slots=True)
class LossRow:
    """One loss off the dock, with the reason on it."""

    movement: FuelMovement
    tank_code: str

    @property
    def litres(self) -> float:
        return self.movement.litres

    @property
    def worth(self) -> Money:
        return Money(self.movement.cost_cents_per_litre * self.movement.quantity_milli // 1000)


@dataclass(frozen=True, slots=True)
class FuelLosses:
    """What the dock lost in a window: written off, and found short at a dip."""

    start: date
    end: date
    rows: tuple[LossRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def litres(self) -> float:
        return sum(row.litres for row in self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def written_off(self) -> int:
        return sum(1 for row in self.rows if row.movement.kind == "loss")

    @property
    def dipped_short(self) -> int:
        return sum(
            1
            for row in self.rows
            if row.movement.kind == "dip" and row.movement.note.startswith("dipped down")
        )


def build_fuel_losses(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> FuelLosses:
    """Every write-off and every dip that found less than the gauge said, in a window."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    movements = FuelMovementRepository(connection, clock).between(start, end)
    tanks = {tank.id: tank for tank in FuelTankRepository(connection, clock).list_all()}
    rows = tuple(
        LossRow(
            movement=movement,
            tank_code=tanks[movement.tank_id].code if movement.tank_id in tanks else "",
        )
        for movement in movements
        if movement.kind == "loss" or movement.note.startswith("dipped down")
    )
    return FuelLosses(start=start, end=end, rows=rows)


@dataclass(frozen=True, slots=True)
class MarginRow:
    """What one tank sold, took and made in a window."""

    tank_code: str
    sales: int
    litres: float
    taken: Money
    cost: Money

    @property
    def margin(self) -> Money:
        return Money(self.taken.cents - self.cost.cents)

    @property
    def per_litre(self) -> Money:
        """What the average litre made, which is the figure that decides the pump price."""
        if not self.litres:
            return Money(0)
        return Money(int(self.margin.cents / self.litres))


@dataclass(frozen=True, slots=True)
class MarginReport:
    """The pump's margin per tank in a window, best first."""

    start: date
    end: date
    rows: tuple[MarginRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def taken(self) -> Money:
        return Money.sum(row.taken for row in self.rows)

    @property
    def margin(self) -> Money:
        return Money.sum(row.margin for row in self.rows)

    @property
    def litres(self) -> float:
        return sum(row.litres for row in self.rows)


def build_margin_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> MarginReport:
    """What each tank made in a window, best margin first."""
    found = build_fuel_sales(connection, clock, start=start, end=end)
    grouped: dict[str, tuple[int, int, int, int]] = {}
    for row in found.rows:
        sales, litres, taken, cost = grouped.get(row.tank_code, (0, 0, 0, 0))
        grouped[row.tank_code] = (
            sales + 1,
            litres + row.movement.quantity_milli,
            taken + row.taken.cents,
            cost + row.movement.cost_cents_per_litre * row.movement.quantity_milli // 1000,
        )
    rows = [
        MarginRow(
            tank_code=code,
            sales=sales,
            litres=litres / 1000,
            taken=Money(taken),
            cost=Money(cost),
        )
        for code, (sales, litres, taken, cost) in grouped.items()
    ]
    rows.sort(key=lambda row: (-row.margin.cents, row.tank_code))
    return MarginReport(start=start, end=end, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class CustomerRow:
    """One boat that buys fuel, and what it took."""

    contract_id: str
    owner_name: str
    sales: int
    litres: float
    taken: Money
    margin: Money


@dataclass(frozen=True, slots=True)
class CustomerReport:
    """Who the pump is really serving, dearest first."""

    start: date
    end: date
    rows: tuple[CustomerRow, ...]
    pump_litres: float

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def litres(self) -> float:
        return sum(row.litres for row in self.rows)

    @property
    def taken(self) -> Money:
        return Money.sum(row.taken for row in self.rows)

    @property
    def share_of_pump(self) -> float:
        """How much of everything sold went on a boat's account rather than over the counter."""
        return 0.0 if not self.pump_litres else self.litres / self.pump_litres


def build_customer_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> CustomerReport:
    """What each boat took off the dock in a window, dearest first."""
    found = build_fuel_sales(connection, clock, start=start, end=end)
    contracts = ContractRepository(connection, clock)
    owners = OwnerRepository(connection, clock)
    grouped: dict[str, tuple[int, int, int, int]] = {}
    for row in found.rows:
        if row.movement.contract_id is None:
            continue
        sales, litres, taken, margin = grouped.get(row.movement.contract_id, (0, 0, 0, 0))
        grouped[row.movement.contract_id] = (
            sales + 1,
            litres + row.movement.quantity_milli,
            taken + row.taken.cents,
            margin + row.margin.cents,
        )
    rows: list[CustomerRow] = []
    for contract_id, (sales, litres, taken, margin) in grouped.items():
        contract = contracts.get(contract_id)
        rows.append(
            CustomerRow(
                contract_id=contract_id,
                owner_name=owners.get(contract.owner_id).name,
                sales=sales,
                litres=litres / 1000,
                taken=Money(taken),
                margin=Money(margin),
            )
        )
    rows.sort(key=lambda row: (-row.litres, row.owner_name))
    return CustomerReport(start=start, end=end, rows=tuple(rows), pump_litres=found.litres)


@dataclass(frozen=True, slots=True)
class MonthRow:
    """One month of pumping."""

    month: str
    litres: float
    taken: Money
    cost: Money

    @property
    def margin(self) -> Money:
        return Money(self.taken.cents - self.cost.cents)


@dataclass(frozen=True, slots=True)
class FuelTrend:
    """The pump month by month, oldest first, which is what a price rise shows up in."""

    start: date
    end: date
    rows: tuple[MonthRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def litres(self) -> float:
        return sum(row.litres for row in self.rows)

    @property
    def margin(self) -> Money:
        return Money.sum(row.margin for row in self.rows)


def build_fuel_trend(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> FuelTrend:
    """The pump's litres and margin month by month, oldest first."""
    found = build_fuel_sales(connection, clock, start=start, end=end)
    grouped: dict[str, tuple[int, int, int]] = {}
    for row in found.rows:
        month = row.movement.moved_on.strftime("%Y-%m")
        litres, taken, cost = grouped.get(month, (0, 0, 0))
        grouped[month] = (
            litres + row.movement.quantity_milli,
            taken + row.taken.cents,
            cost + row.movement.cost_cents_per_litre * row.movement.quantity_milli // 1000,
        )
    rows = [
        MonthRow(month=month, litres=litres / 1000, taken=Money(taken), cost=Money(cost))
        for month, (litres, taken, cost) in sorted(grouped.items())
    ]
    return FuelTrend(start=start, end=end, rows=tuple(rows))


#: The event the pump price writes, and the only one this report reads.
PRICE_ACTION = "fuel.price"


@dataclass(frozen=True, slots=True)
class PriceRow:
    """One change to a tank's cost or pump price."""

    at: str
    tank_code: str
    cost_cents_per_litre: int | None
    price_cents_per_litre: int | None

    @property
    def day(self) -> str:
        return self.at[:10]

    @property
    def margin_cents(self) -> int | None:
        """What the litre made after the change, when both figures were written."""
        if self.cost_cents_per_litre is None or self.price_cents_per_litre is None:
            return None
        return self.price_cents_per_litre - self.cost_cents_per_litre


@dataclass(frozen=True, slots=True)
class PriceHistory:
    """Every price change on the dock in a window, oldest first."""

    start: date
    end: date
    rows: tuple[PriceRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)


def build_price_history(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> PriceHistory:
    """Read the price changes out of the trail: when diesel moved, and by how much."""
    if end <= start:
        raise ValidationError("a window has to end after it starts", given=f"{start}..{end}")
    events = AuditRepository(connection, clock).between(
        f"{start.isoformat()}T00:00:00", f"{end.isoformat()}T00:00:00"
    )
    rows: list[PriceRow] = []
    for event in events:
        if event.action != PRICE_ACTION:
            continue
        detail = json.loads(event.detail) if event.detail else {}
        cost = detail.get("cost_cents")
        price = detail.get("price_cents")
        rows.append(
            PriceRow(
                at=event.at,
                tank_code=str(detail.get("code", "")),
                cost_cents_per_litre=None if cost is None else int(cost),
                price_cents_per_litre=None if price is None else int(price),
            )
        )
    return PriceHistory(start=start, end=end, rows=tuple(rows))


@dataclass(frozen=True, slots=True)
class DipRow:
    """One tank's dips in a window, and the direction they moved the gauge."""

    tank_code: str
    dips: int
    up_milli: int
    down_milli: int

    @property
    def up(self) -> float:
        return self.up_milli / 1000

    @property
    def down(self) -> float:
        return self.down_milli / 1000

    @property
    def net_milli(self) -> int:
        """What the dips added to the tank over the window, negative when it lost fuel."""
        return self.up_milli - self.down_milli


@dataclass(frozen=True, slots=True)
class DipReport:
    """What the dipstick found in a window, and which way the gauges are wrong."""

    start: date
    end: date
    rows: tuple[DipRow, ...]

    @property
    def dips(self) -> int:
        return sum(row.dips for row in self.rows)

    @property
    def net_milli(self) -> int:
        return sum(row.net_milli for row in self.rows)

    @property
    def tanks(self) -> int:
        return len(self.rows)


def build_dip_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> DipReport:
    """Every dip in a window, by tank, with the direction it moved the gauge.

    A gauge that reads high all season is fuel the yard paid for and never sold, and the dips are
    the only record of it. The net is the honest number: a tank dipped up three times is a gauge
    reading low, which flatters the stock and hides a loss somewhere else.
    """
    movements = FuelMovementRepository(connection, clock).between(start, end)
    tanks = {tank.id: tank for tank in FuelTankRepository(connection, clock).list_all()}
    counted: dict[str, list[int]] = {}
    for movement in movements:
        if movement.kind != "dip" or movement.drift_milli is None:
            continue
        row = counted.setdefault(movement.tank_id, [0, 0, 0])
        row[0] += 1
        if movement.drift_milli > 0:
            row[1] += movement.drift_milli
        else:
            row[2] += -movement.drift_milli
    rows = tuple(
        DipRow(tank_code=tanks[tank_id].code, dips=found, up_milli=up, down_milli=down)
        for tank_id, (found, up, down) in counted.items()
        if tank_id in tanks
    )
    ordered = tuple(sorted(rows, key=lambda row: (abs(row.net_milli), row.tank_code), reverse=True))
    return DipReport(start=start, end=end, rows=ordered)
