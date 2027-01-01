"""Revenue recognised from issued invoices, by charge kind and by month."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class RevenueReport:
    period: DateRange
    by_kind: dict[ChargeKind, Money]

    @property
    def total(self) -> Money:
        return Money.sum(self.by_kind.values())


def revenue_for_period(connection: sqlite3.Connection, period: DateRange) -> RevenueReport:
    """Totals per charge kind for invoices issued in the period.

    Voids and credits reduce revenue on their own days. Drafts have no postings.
    """
    rows = movements(
        connection,
        "SELECT l.kind AS kind, sum((l.amount_cents-l.credited)) AS amount "
        "FROM movements l "
        "WHERE l.kind IS NOT NULL "
        "GROUP BY l.kind ORDER BY l.kind",
        period,
    )
    return RevenueReport(
        period=period,
        by_kind={
            ChargeKind.parse(text(row, "kind")): Money(integer(row, "amount")) for row in rows
        },
    )


def revenue_by_month(connection: sqlite3.Connection, period: DateRange) -> dict[str, Money]:
    rows = movements(
        connection,
        "SELECT substr(l.day, 1, 7) AS month, sum((l.amount_cents-l.credited)) AS amount "
        "FROM movements l "
        "WHERE l.kind IS NOT NULL "
        "GROUP BY month ORDER BY month",
        period,
    )
    return {text(row, "month"): Money(integer(row, "amount")) for row in rows}


@dataclass(frozen=True, slots=True)
class RevenueSeries:
    """Revenue recognised month by month, split by the kind of charge behind it."""

    period: DateRange
    months: tuple[str, ...]
    by_kind: dict[ChargeKind, dict[str, Money]]

    @property
    def kinds(self) -> tuple[ChargeKind, ...]:
        """The kinds that earned something in the window, largest first."""
        totals = {kind: Money.sum(monthly.values()) for kind, monthly in self.by_kind.items()}
        return tuple(sorted(totals, key=lambda kind: (-totals[kind].cents, kind.value)))

    def month_total(self, month: str) -> Money:
        return Money.sum(monthly.get(month, Money.zero()) for monthly in self.by_kind.values())

    @property
    def total(self) -> Money:
        return Money.sum(amount for monthly in self.by_kind.values() for amount in monthly.values())


def revenue_series(connection: sqlite3.Connection, period: DateRange) -> RevenueSeries:
    """Revenue by month and charge kind across a window, oldest month first.

    The single-period report answers what a month earned; this answers what the season earned
    and which part of the tariff earned it, so a marina can see power income falling while
    berthing holds rather than reading two reports and subtracting.
    """
    rows = movements(
        connection,
        "SELECT substr(l.day, 1, 7) AS month, l.kind AS kind,"
        " sum((l.amount_cents-l.credited)) AS amount"
        " FROM movements l"
        " WHERE l.kind IS NOT NULL"
        " GROUP BY month, kind ORDER BY month, kind",
        period,
    )
    months: list[str] = []
    by_kind: dict[ChargeKind, dict[str, Money]] = {}
    for row in rows:
        month = text(row, "month")
        kind = ChargeKind.parse(text(row, "kind"))
        if month not in months:
            months.append(month)
        by_kind.setdefault(kind, {})[month] = Money(integer(row, "amount"))
    return RevenueSeries(period=period, months=tuple(months), by_kind=by_kind)


@dataclass(frozen=True, slots=True)
class DockRevenue:
    """What one dock's berths earned in a window, split by the kind of charge."""

    dock_name: str
    by_kind: dict[ChargeKind, Money]

    @property
    def total(self) -> Money:
        return Money.sum(self.by_kind.values())


def revenue_by_dock(connection: sqlite3.Connection, period: DateRange) -> tuple[DockRevenue, ...]:
    """Revenue per dock for a window, largest first.

    A marina prices and repairs by dock, so the revenue has to be readable that way: a pontoon
    that earns the least and costs the most is a decision about the tariff, not about an owner.
    """
    rows = movements(
        connection,
        "SELECT d.name AS dock_name, l.kind AS kind, sum((l.amount_cents-l.credited)) AS amount"
        " FROM movements l"
        " JOIN berths b ON b.id = l.berth_id"
        " JOIN docks d ON d.id = b.dock_id"
        " WHERE l.kind IS NOT NULL"
        " GROUP BY dock_name, kind ORDER BY dock_name, kind",
        period,
    )
    collected: dict[str, dict[ChargeKind, Money]] = {}
    for row in rows:
        name = text(row, "dock_name")
        kind = ChargeKind.parse(text(row, "kind"))
        collected.setdefault(name, {})[kind] = Money(integer(row, "amount"))
    found = [DockRevenue(dock_name=name, by_kind=amounts) for name, amounts in collected.items()]
    found.sort(key=lambda dock: (-dock.total.cents, dock.dock_name))
    return tuple(found)
