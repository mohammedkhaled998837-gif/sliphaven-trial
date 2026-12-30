"""What each berth earned against what it cost to keep.

Revenue per berth says which berth is worth having. Repair money per berth says which one is eating
the season. Read together they answer the question a dock actually asks before a winter of work: is
this berth worth fixing, or is it the reason the season was thin.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.domain.reports.berth_money import build_berth_money
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import WorkOrderStatus
from sliphaven.store.repositories.common import integer, text

_COSTS = (
    "SELECT berth_id, count(*) AS jobs, coalesce(sum(cost_cents), 0) AS cost_cents "
    "FROM work_orders "
    "WHERE status = ? AND berth_id IS NOT NULL AND completed_on >= ? AND completed_on < ? "
    "GROUP BY berth_id"
)


@dataclass(frozen=True, slots=True)
class BerthCost:
    """One berth's money in and money out for the window."""

    berth_code: str
    dock_code: str
    billed: Money
    cost: Money
    jobs: int

    @property
    def net(self) -> Money:
        return self.billed - self.cost

    @property
    def cost_share(self) -> Decimal:
        """What the work cost as a share of what the berth billed, to three places."""
        if self.billed.cents == 0:
            return Decimal(0)
        return (Decimal(self.cost.cents) / Decimal(self.billed.cents)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class CostReport:
    period: DateRange
    rows: tuple[BerthCost, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(row.billed for row in self.rows)

    @property
    def cost(self) -> Money:
        return Money.sum(row.cost for row in self.rows)

    @property
    def net(self) -> Money:
        return self.billed - self.cost

    @property
    def losing(self) -> tuple[BerthCost, ...]:
        """Berths where the repair money came to more than the berth billed."""
        return tuple(row for row in self.rows if row.cost.cents > row.billed.cents)


def build_cost_report(connection: sqlite3.Connection, period: DateRange) -> CostReport:
    """Every berth's revenue against the repair money spent on it inside the window."""
    money = build_berth_money(connection, period)
    costs = {
        text(row, "berth_id"): (Money(integer(row, "cost_cents")), integer(row, "jobs"))
        for row in connection.execute(
            _COSTS,
            (WorkOrderStatus.DONE.value, period.start.isoformat(), period.end.isoformat()),
        ).fetchall()
    }
    rows: list[BerthCost] = []
    for found in money.rows:
        cost, jobs = costs.pop(found.berth_id, (Money.zero(), 0))
        rows.append(
            BerthCost(
                berth_code=found.berth_code,
                dock_code=found.dock_code,
                billed=found.billed,
                cost=cost,
                jobs=jobs,
            )
        )
    for berth_id, (cost, jobs) in costs.items():
        rows.append(
            BerthCost(
                berth_code=berth_id,
                dock_code="?",
                billed=Money.zero(),
                cost=cost,
                jobs=jobs,
            )
        )
    rows.sort(key=lambda row: (-row.cost.cents, row.berth_code))
    return CostReport(period=period, rows=tuple(rows))
