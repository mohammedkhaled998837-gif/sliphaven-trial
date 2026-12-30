"""Revenue recognised from issued invoices, by charge kind and by month."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import ChargeKind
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

    Voided and draft invoices contribute nothing: revenue is recognised when a
    document is issued, not when it is prepared.
    """
    rows = connection.execute(
        "SELECT l.kind AS kind, sum(l.amount_cents) AS amount "
        "FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id "
        "WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ? "
        "GROUP BY l.kind ORDER BY l.kind",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return RevenueReport(
        period=period,
        by_kind={
            ChargeKind.parse(text(row, "kind")): Money(integer(row, "amount")) for row in rows
        },
    )


def revenue_by_month(connection: sqlite3.Connection, period: DateRange) -> dict[str, Money]:
    rows = connection.execute(
        "SELECT substr(i.period_start, 1, 7) AS month, sum(l.amount_cents) AS amount "
        "FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id "
        "WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ? "
        "GROUP BY month ORDER BY month",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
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
    rows = connection.execute(
        "SELECT substr(i.period_start, 1, 7) AS month, l.kind AS kind,"
        " sum(l.amount_cents) AS amount"
        " FROM invoice_lines l JOIN invoices i ON i.id = l.invoice_id"
        " WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?"
        " GROUP BY month, kind ORDER BY month, kind",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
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
    rows = connection.execute(
        "SELECT d.name AS dock_name, l.kind AS kind, sum(l.amount_cents) AS amount"
        " FROM invoice_lines l"
        " JOIN invoices i ON i.id = l.invoice_id"
        " JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id"
        " JOIN berths b ON b.id = c.berth_id"
        " JOIN docks d ON d.id = b.dock_id"
        " WHERE i.status = 'issued' AND i.period_start >= ? AND i.period_start < ?"
        " GROUP BY dock_name, kind ORDER BY dock_name, kind",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    collected: dict[str, dict[ChargeKind, Money]] = {}
    for row in rows:
        name = text(row, "dock_name")
        kind = ChargeKind.parse(text(row, "kind"))
        collected.setdefault(name, {})[kind] = Money(integer(row, "amount"))
    found = [DockRevenue(dock_name=name, by_kind=amounts) for name, amounts in collected.items()]
    found.sort(key=lambda dock: (-dock.total.cents, dock.dock_name))
    return tuple(found)
