"""What came in at the desk, day by day and method by method.

The cash report answers where the marina stands; this one answers what happened at
the desk: on which day, by which method, and how many payments. It is the sheet the
office checks against the till and the bank slip at the end of the day, so the
figures are read from the payments themselves rather than from invoice totals.

A payment that arrived in cash and one that arrived by transfer are the same money
to the ledger and different money to a person counting a drawer, which is why the
method is a column and not a footnote.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.domain.reports.series import month_windows
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class DayTakings:
    """One day at the desk: how many payments, and what each method took."""

    day: date
    by_method: dict[str, Money]
    count: int
    reversed_by_method: dict[str, Money] = field(default_factory=dict)

    @property
    def total(self) -> Money:
        return Money.sum(self.by_method.values())

    @property
    def reversed_total(self) -> Money:
        """What was taken back off this day's money after it had been counted."""
        return Money.sum(self.reversed_by_method.values())

    @property
    def net(self) -> Money:
        """What the day is worth once the money that came back is off it."""
        return self.total - self.reversed_total


@dataclass(frozen=True, slots=True)
class TakingsReport:
    period: DateRange
    rows: tuple[DayTakings, ...]

    @property
    def methods(self) -> tuple[str, ...]:
        """Every method that took money in the window, largest total first."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            for method, amount in row.by_method.items():
                totals[method] = totals.get(method, Money.zero()) + amount
        return tuple(sorted(totals, key=lambda method: (-totals[method].cents, method)))

    def by_method(self) -> dict[str, Money]:
        totals: dict[str, Money] = {method: Money.zero() for method in self.methods}
        for row in self.rows:
            for method, amount in row.by_method.items():
                totals[method] = totals[method] + amount
        return totals

    @property
    def total(self) -> Money:
        return Money.sum(row.total for row in self.rows)

    @property
    def count(self) -> int:
        return sum(row.count for row in self.rows)

    @property
    def days(self) -> int:
        return len(self.rows)

    @property
    def reversed_total(self) -> Money:
        """Money banked in the window and later taken back."""
        return Money.sum(row.reversed_total for row in self.rows)

    @property
    def net(self) -> Money:
        """What the window is worth once the reversals are off it."""
        return self.total - self.reversed_total

    def reversed_by_method(self) -> dict[str, Money]:
        """The money taken back, per method, so a drawer can be short for a reason."""
        totals: dict[str, Money] = {method: Money.zero() for method in self.methods}
        for row in self.rows:
            for method, amount in row.reversed_by_method.items():
                totals[method] = totals.get(method, Money.zero()) + amount
        return totals


def build_takings(connection: sqlite3.Connection, period: DateRange) -> TakingsReport:
    """Every payment in the window, grouped by the day it was received and its method."""
    rows = connection.execute(
        "SELECT received_on AS day, method AS method, sum(amount_cents) AS total,"
        " count(*) AS payments FROM payments"
        " WHERE received_on >= ? AND received_on < ?"
        " GROUP BY day, method ORDER BY day, method",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    by_day: dict[date, dict[str, Money]] = {}
    counts: dict[date, int] = {}
    for row in rows:
        day = date.fromisoformat(text(row, "day"))
        method = text(row, "method")
        by_day.setdefault(day, {})[method] = Money(integer(row, "total"))
        counts[day] = counts.get(day, 0) + integer(row, "payments")
    taken_back = _reversed_by_day(connection, period)
    return TakingsReport(
        period=period,
        rows=tuple(
            DayTakings(
                day=day,
                by_method=by_day[day],
                count=counts[day],
                reversed_by_method=taken_back.get(day, {}),
            )
            for day in sorted(by_day)
        ),
    )


def _reversed_by_day(
    connection: sqlite3.Connection, period: DateRange
) -> dict[date, dict[str, Money]]:
    """The money received in the window that was later taken back, per day and method.

    A reversal can land in a later month than the payment, so the window is the day the money
    arrived: the drawer counted it then, and the correction is what makes that count wrong now.
    """
    rows = connection.execute(
        "SELECT received_on AS day, method AS method, sum(amount_cents) AS total"
        " FROM payments"
        " WHERE received_on >= ? AND received_on < ? AND reversed_on IS NOT NULL"
        " GROUP BY day, method ORDER BY day, method",
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    found: dict[date, dict[str, Money]] = {}
    for row in rows:
        day = date.fromisoformat(text(row, "day"))
        found.setdefault(day, {})[text(row, "method")] = Money(integer(row, "total"))
    return found


@dataclass(frozen=True, slots=True)
class DockTakings:
    """What one dock paid in over a window, and how many payments that was."""

    dock_name: str
    count: int
    by_method: dict[str, Money]

    @property
    def total(self) -> Money:
        return Money.sum(self.by_method.values())


def takings_by_dock(connection: sqlite3.Connection, period: DateRange) -> tuple[DockTakings, ...]:
    """Money received per dock in a window, largest first.

    A payment settles an invoice, the invoice belongs to a contract, and the contract sits on a
    berth of a dock: that chain is the only honest way to say which pontoon paid. A payment on a
    short stay has no contract, so it lands under the berth the stay used.
    """
    rows = connection.execute(
        """
        SELECT coalesce(d.name, 'unberth') AS dock_name, p.method AS method,
               sum(p.amount_cents) AS amount, count(*) AS moves
          FROM payments p
          JOIN invoices i ON i.id = p.invoice_id
          LEFT JOIN contracts c ON i.subject_kind = 'contract' AND c.id = i.subject_id
          LEFT JOIN stays s ON i.subject_kind = 'stay' AND s.id = i.subject_id
          LEFT JOIN berths b ON b.id = coalesce(c.berth_id, s.berth_id)
          LEFT JOIN docks d ON d.id = b.dock_id
         WHERE p.received_on BETWEEN ? AND ?
         GROUP BY dock_name, method
         ORDER BY dock_name, method
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    collected: dict[str, dict[str, Money]] = {}
    counts: dict[str, int] = {}
    for row in rows:
        name = text(row, "dock_name")
        collected.setdefault(name, {})[text(row, "method")] = Money(integer(row, "amount"))
        counts[name] = counts.get(name, 0) + integer(row, "moves")
    found = [
        DockTakings(dock_name=name, count=counts[name], by_method=methods)
        for name, methods in collected.items()
    ]
    found.sort(key=lambda dock: (-dock.total.cents, dock.dock_name))
    return tuple(found)


def takings_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, TakingsReport]]:
    """The desk's takings repeated backwards from a month, oldest first.

    A month on its own answers what came in; the series answers whether the desk is taking less
    than it did, which is the question a season asks in its last weeks.
    """
    wanted = month_windows(months, ending=ending)
    return [
        (period.start.strftime("%Y-%m"), build_takings(connection, period)) for period in wanted
    ]
