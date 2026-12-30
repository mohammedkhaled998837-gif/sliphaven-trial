"""Dockside work that is still open, and how late it is.

A work order that is open is a promise the marina made to somebody. The spend report says what the
work cost; this says what is still owed, which is the part that decides whether the dock is ready
for the season.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.money import Money
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class OpenWork:
    """One open work order with the days it has been open and the days it is late."""

    id: str
    summary: str
    opened_on: date
    due_on: date | None
    where: str
    contractor: str
    cost: Money
    estimate: Money = field(default_factory=Money.zero)

    def age_days(self, on: date) -> int:
        return max(0, (on - self.opened_on).days)

    def late_days(self, on: date) -> int:
        """Days past the promised date, and nothing when no date was promised."""
        if self.due_on is None:
            return 0
        return max(0, (on - self.due_on).days)


@dataclass(frozen=True, slots=True)
class BacklogReport:
    on: date
    rows: tuple[OpenWork, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def committed(self) -> Money:
        """What the open work is expected to cost, at the estimates written when it opened."""
        return Money.sum(row.estimate for row in self.rows)

    @property
    def unpriced(self) -> tuple[OpenWork, ...]:
        """Open jobs nobody has put a number on yet."""
        return tuple(row for row in self.rows if row.estimate.is_zero)

    @property
    def late(self) -> tuple[OpenWork, ...]:
        return tuple(row for row in self.rows if row.late_days(self.on) > 0)

    @property
    def oldest_days(self) -> int:
        return max((row.age_days(self.on) for row in self.rows), default=0)


_OPEN_WORK = (
    "SELECT w.id, w.summary, w.opened_on, w.due_on, w.contractor, w.cost_cents, w.estimate_cents, "
    "       coalesce(b.code, d.code, '') AS site "
    "FROM work_orders w "
    "LEFT JOIN berths b ON b.id = w.berth_id "
    "LEFT JOIN docks d ON d.id = w.dock_id "
    "WHERE w.status = 'open' "
    "ORDER BY w.due_on IS NULL, w.due_on, w.opened_on"
)


def build_backlog(connection: sqlite3.Connection, *, on: date) -> BacklogReport:
    """Every open work order, oldest promise first, with what it is late by."""
    rows = connection.execute(_OPEN_WORK).fetchall()
    return BacklogReport(
        on=on,
        rows=tuple(
            OpenWork(
                id=text(row, "id"),
                summary=text(row, "summary"),
                opened_on=date.fromisoformat(text(row, "opened_on")),
                due_on=None
                if opt_text(row, "due_on") is None
                else date.fromisoformat(opt_text(row, "due_on") or ""),
                where=text(row, "site"),
                contractor=opt_text(row, "contractor") or "the yard",
                cost=Money(integer(row, "cost_cents")),
                estimate=Money(integer(row, "estimate_cents")),
            )
            for row in rows
        ),
    )
