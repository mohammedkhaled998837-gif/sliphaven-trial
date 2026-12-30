"""How the marina's own prices have moved, season by season.

A tariff is the marina's one decision that changes every bill at once, and the office makes it from
memory more often than from the record. This reads the plans in force, in the order they started, so
a rise is a row with the number before it rather than a recollection of what it used to be.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.spec.enums import BerthClass, RateUnit, Season
from sliphaven.store.repositories.common import integer, text

_PLANS = (
    "SELECT code, berth_class, season, unit, amount_cents, effective_from "
    "FROM rate_plans ORDER BY berth_class, season, unit, effective_from, code"
)


@dataclass(frozen=True, slots=True)
class TariffStep:
    """One plan, with the plan it replaced and what moved between them."""

    code: str
    berth_class: BerthClass
    season: Season
    unit: RateUnit
    amount: Money
    effective_from: date
    previous: Money | None = None

    @property
    def change(self) -> Money:
        """What the price moved by, or nothing when this is the first plan of its kind."""
        if self.previous is None:
            return Money.zero()
        return self.amount - self.previous

    @property
    def share(self) -> Decimal:
        """How far the price moved, as a share of the plan it replaced."""
        if self.previous is None or self.previous.cents == 0:
            return Decimal(0)
        return (Decimal(self.change.cents) / Decimal(self.previous.cents)).quantize(
            Decimal("0.001")
        )


@dataclass(frozen=True, slots=True)
class TariffHistory:
    rows: tuple[TariffStep, ...]

    @property
    def rises(self) -> tuple[TariffStep, ...]:
        return tuple(row for row in self.rows if row.change.cents > 0)

    @property
    def cuts(self) -> tuple[TariffStep, ...]:
        return tuple(row for row in self.rows if row.change.cents < 0)


def build_tariff_history(connection: sqlite3.Connection) -> TariffHistory:
    """Every plan in the order it took effect, with what it replaced."""
    steps: list[TariffStep] = []
    last: dict[tuple[str, str, str], Money] = {}
    for row in connection.execute(_PLANS).fetchall():
        key = (text(row, "berth_class"), text(row, "season"), text(row, "unit"))
        amount = Money(integer(row, "amount_cents"))
        steps.append(
            TariffStep(
                code=text(row, "code"),
                berth_class=BerthClass.parse(key[0]),
                season=Season.parse(key[1]),
                unit=RateUnit.parse(key[2]),
                amount=amount,
                effective_from=date.fromisoformat(text(row, "effective_from")),
                previous=last.get(key),
            )
        )
        last[key] = amount
    return TariffHistory(rows=tuple(steps))
