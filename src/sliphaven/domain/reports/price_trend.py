"""What the shelf's lines cost month by month, and which ones are climbing.

A fender that cost nine pounds in spring costs eleven by autumn, and the yard finds out when the
season's store spend is twice last year's with nothing on the shelf to show for it. The price of a
line is not one number: it is what each delivery actually paid, and the movement carries that.

So this reads the deliveries of a window and puts them per line and per month: what came in, at what
price, and how far the last price has moved from the first. A line that has climbed is a line to
re-price on the tariff before the margin quietly goes.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.spec.entities import StoreItem
from sliphaven.store.repositories.store_items import StoreItemRepository, StoreMovementRepository


@dataclass(frozen=True, slots=True)
class PriceMonth:
    """One line in one month: what came in, and what it cost each."""

    month: str
    quantity_milli: int
    unit_cost: Money


@dataclass(frozen=True, slots=True)
class PriceTrendRow:
    """One line's deliveries over the window, oldest month first."""

    item: StoreItem
    months: tuple[PriceMonth, ...]

    @property
    def first(self) -> Money:
        return self.months[0].unit_cost

    @property
    def last(self) -> Money:
        return self.months[-1].unit_cost

    @property
    def change_cents(self) -> int:
        return self.last.cents - self.first.cents

    @property
    def change_bps(self) -> int:
        """The move from the first price to the last, in basis points of the first."""
        if self.first.cents == 0:
            return 0
        return round(10000 * self.change_cents / self.first.cents)

    @property
    def climbed(self) -> bool:
        return self.change_cents > 0


@dataclass(frozen=True, slots=True)
class PriceTrend:
    """Every line that came in during the window, the biggest climb first."""

    start: date
    end: date
    rows: tuple[PriceTrendRow, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def climbed(self) -> int:
        return sum(1 for row in self.rows if row.climbed)

    @property
    def worst_bps(self) -> int:
        return max((row.change_bps for row in self.rows), default=0)


def _month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def build_price_trend(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    start: date,
    end: date,
) -> PriceTrend:
    """The deliveries of a window, per line and per month, biggest climb first."""
    movements = StoreMovementRepository(connection, clock).between(start, end)
    items = StoreItemRepository(connection, clock)
    seen: dict[str, StoreItem] = {}
    buckets: dict[str, dict[str, list[int]]] = {}
    for movement in movements:
        if movement.kind != "received":
            continue
        if movement.item_id not in seen:
            seen[movement.item_id] = items.get(movement.item_id)
        months = buckets.setdefault(movement.item_id, {})
        month = months.setdefault(_month_key(movement.moved_on), [0, 0])
        month[0] += movement.quantity_milli
        # The last delivery in the month is the price that month is remembered at.
        month[1] = movement.unit_cost.cents
    rows: list[PriceTrendRow] = []
    for item_id, months in buckets.items():
        ordered = tuple(
            PriceMonth(month=key, quantity_milli=value[0], unit_cost=Money(value[1]))
            for key, value in sorted(months.items())
        )
        rows.append(PriceTrendRow(item=seen[item_id], months=ordered))
    rows.sort(key=lambda row: row.change_bps, reverse=True)
    return PriceTrend(start=start, end=end, rows=tuple(rows))
