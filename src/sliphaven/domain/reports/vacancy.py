"""Berths that are about to come free, and what they are worth to fill.

The renewals list looks at contracts ending. This looks at the berth: which one is free today, which
one frees up inside the window, what the marina would earn if it filled it, and who is on it now. A
berth that frees in a fortnight is a phone call this week, not a note for the season.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.spec.enums import BerthStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import text
from sliphaven.store.repositories.docks import DockRepository

_DAYS_IN_RATE_MONTH = 30


@dataclass(frozen=True, slots=True)
class Vacancy:
    """One berth, the day it comes free and the boat that is leaving it."""

    berth_code: str
    dock_code: str
    free_on: date | None
    held_by: str
    free_days: int
    daily_rate: Money

    @property
    def worth(self) -> Money:
        """What the berth would earn over the days it stands free inside the window."""
        return Money(self.daily_rate.cents * self.free_days)


@dataclass(frozen=True, slots=True)
class VacancyReport:
    on: date
    days: int
    rows: tuple[Vacancy, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def free_today(self) -> tuple[Vacancy, ...]:
        return tuple(row for row in self.rows if row.free_on is None)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)


def _holder(connection: sqlite3.Connection, berth_id: str, on: date) -> tuple[date | None, str]:
    """The day the berth's current agreement ends, and who holds it."""
    row = connection.execute(
        "SELECT end_date AS ends, 'contract' AS kind, "
        "  (SELECT name FROM owners o JOIN contracts c2 ON c2.owner_id = o.id "
        "    WHERE c2.id = contracts.id) AS who "
        "FROM contracts WHERE berth_id = ? AND status IN ('active', 'suspended') "
        "  AND start_date <= ? AND end_date > ? "
        "UNION ALL "
        "SELECT departure_date, 'stay', "
        "  (SELECT name FROM owners o JOIN stays s2 ON s2.owner_id = o.id WHERE s2.id = stays.id) "
        "FROM stays WHERE berth_id = ? AND status IN ('planned', 'checked_in') "
        "  AND arrival_date <= ? AND departure_date > ? "
        "ORDER BY ends LIMIT 1",
        (
            berth_id,
            on.isoformat(),
            on.isoformat(),
            berth_id,
            on.isoformat(),
            on.isoformat(),
        ),
    ).fetchone()
    if row is None:
        return None, ""
    return date.fromisoformat(text(row, "ends")), text(row, "who")


def build_vacancy_report(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    on: date,
    days: int = 30,
    daily_rate: Money,
) -> VacancyReport:
    """Every bookable berth and the day it comes free inside the window."""
    berths = [
        berth
        for berth in BerthRepository(connection, clock).list_all()
        if berth.status is BerthStatus.IN_SERVICE
    ]
    docks = {dock.id: dock.code for dock in DockRepository(connection, clock).list_all()}
    window = date.fromordinal(on.toordinal() + days)
    rows: list[Vacancy] = []
    for berth in berths:
        free_on, who = _holder(connection, berth.id, on)
        if free_on is not None and free_on > window:
            continue
        free_days = days if free_on is None else max(0, (window - free_on).days)
        rows.append(
            Vacancy(
                berth_code=berth.code,
                dock_code=docks.get(berth.dock_id, "?"),
                free_on=free_on,
                held_by=who,
                free_days=free_days,
                daily_rate=daily_rate,
            )
        )
    rows.sort(key=lambda row: (row.free_on is not None, row.free_on or on, row.berth_code))
    return VacancyReport(on=on, days=days, rows=tuple(rows))
