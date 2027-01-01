"""What each berth brought in, and what it still owes.

A dock earns by the berth, not by the marina. The totals say the season was good; this says which
berth paid for the season and which one stood empty, which is the question a haul-out or a
re-pricing actually turns on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, text

_MONEY = """
 SELECT berth_id, sum(total_cents-credited_cents) billed, sum(paid_cents) settled,
        sum(outstanding) outstanding FROM balances GROUP BY berth_id
"""

_ALL_BERTHS = (
    "SELECT b.id AS berth_id, b.code AS berth_code, d.code AS dock_code "
    "FROM berths b JOIN docks d ON d.id = b.dock_id "
    "ORDER BY d.code, b.code"
)


@dataclass(frozen=True, slots=True)
class BerthMoney:
    """One berth's money for the window: what it billed, what came in, what is owed."""

    berth_id: str
    berth_code: str
    dock_code: str
    billed: Money
    settled: Money
    outstanding: Money

    @property
    def silent(self) -> bool:
        """True when the berth billed nothing in the window, which is money that never happened."""
        return self.billed.is_zero


@dataclass(frozen=True, slots=True)
class BerthMoneyReport:
    period: DateRange
    rows: tuple[BerthMoney, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(row.billed for row in self.rows)

    @property
    def settled(self) -> Money:
        return Money.sum(row.settled for row in self.rows)

    @property
    def outstanding(self) -> Money:
        return Money.sum(row.outstanding for row in self.rows)

    @property
    def silent(self) -> tuple[BerthMoney, ...]:
        return tuple(row for row in self.rows if row.silent)


def _totals(
    connection: sqlite3.Connection, period: DateRange
) -> dict[str, tuple[Money, Money, Money]]:
    return {
        text(row, "berth_id"): (
            Money(integer(row, "billed")),
            Money(integer(row, "settled")),
            Money(integer(row, "outstanding")),
        )
        for row in movements(connection, _MONEY, period)
    }


def build_berth_money(
    connection: sqlite3.Connection, period: DateRange, *, dock: str | None = None
) -> BerthMoneyReport:
    """Every berth's money for invoices issued in the window, silent berths included.

    A berth with no invoice is not absent from the report: it is the row that says the marina had
    the berth and earned nothing on it.
    """
    totals = _totals(connection, period)
    rows: list[BerthMoney] = []
    for row in connection.execute(_ALL_BERTHS).fetchall():
        dock_code = text(row, "dock_code")
        if dock is not None and dock_code != dock:
            continue
        berth_id = text(row, "berth_id")
        billed, settled, outstanding = totals.get(
            berth_id, (Money.zero(), Money.zero(), Money.zero())
        )
        rows.append(
            BerthMoney(
                berth_id=berth_id,
                berth_code=text(row, "berth_code"),
                dock_code=dock_code,
                billed=billed,
                settled=settled,
                outstanding=outstanding,
            )
        )
    rows.sort(key=lambda found: (-found.billed.cents, found.dock_code, found.berth_code))
    return BerthMoneyReport(period=period, rows=tuple(rows))
