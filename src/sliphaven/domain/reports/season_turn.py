"""The sheet the office reads in the week a season turns.

Two seasons meet on one day: the contracts that end, the money that has to go back with them, the
agreements that start after the turn, and the meters that will be read for the first time. Read on
the day, each of those is a separate report; read together they are the week's work.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.domain.reports.deposits import deposits_held
from sliphaven.domain.reports.renewals import expiring_contracts
from sliphaven.money import Money
from sliphaven.periods import DateRange, season_bounds
from sliphaven.store.repositories.common import integer


@dataclass(frozen=True, slots=True)
class SeasonTurn:
    """What the turn costs and what it collects, in one place."""

    on: date
    turn_on: date
    contracts_ending: int
    billed_last_season: Money
    deposits_to_return: Money
    deposits_held_for: int
    agreements_after: int
    meters_unread: int
    renewals_drafted: int

    @property
    def days_to_turn(self) -> int:
        return (self.turn_on - self.on).days

    @property
    def undrafted(self) -> int:
        """Contracts ending that nobody has drafted a renewal for yet."""
        return self.contracts_ending - self.renewals_drafted


def _turn_on(on: date) -> date:
    """The day the season holding ``on`` gives way to the next one."""
    _, season = season_bounds(on)
    _, following = season_bounds(season.end)
    return following.start


def _deposits_to_return(
    connection: sqlite3.Connection, turn_on: date, on: date
) -> tuple[Money, int]:
    """Deposits still held for contracts that ended before the turn."""
    held = [row for row in deposits_held(connection, on=on) if row.ended_on is not None]
    returning = [row for row in held if (row.ended_on or turn_on) < turn_on]
    return Money.sum(row.held for row in returning), len(returning)


def _agreements_after(connection: sqlite3.Connection, turn_on: date, days: int) -> int:
    """Contracts and stays that start inside the first week of the new season."""
    window_end = turn_on + timedelta(days=days)
    row = connection.execute(
        "SELECT (SELECT count(*) FROM contracts WHERE start_date >= ? AND start_date < ?) + "
        "(SELECT count(*) FROM stays WHERE arrival_date >= ? AND arrival_date < ?) AS total",
        (
            turn_on.isoformat(),
            window_end.isoformat(),
            turn_on.isoformat(),
            window_end.isoformat(),
        ),
    ).fetchone()
    return integer(row, "total") if row is not None else 0


def _meters_unread(connection: sqlite3.Connection, on: date, turn_on: date) -> int:
    """Running contracts that have no meter reading for the last month before the turn.

    A meter that was never read is a month of power the marina cannot charge for, and the turn is
    the last moment the boat is still in the water to be read.
    """
    since = (turn_on - timedelta(days=31)).isoformat()
    row = connection.execute(
        "SELECT count(*) AS total FROM contract_terms c WHERE c.start_date <= ? "
        "AND ? BETWEEN c.since AND c.until_day AND c.agreed_end > ? AND NOT EXISTS ("
        "  SELECT 1 FROM power_intervals m WHERE m.contract_id = c.id AND m.read_on >= ?"
        " AND m.read_on <= ?)",
        (on.isoformat(), on.isoformat(), on.isoformat(), since, on.isoformat()),
    ).fetchone()
    return integer(row, "total") if row is not None else 0


def build_season_turn(
    connection: sqlite3.Connection, clock: Clock, *, on: date, days: int = 7
) -> SeasonTurn:
    """Everything the week of the turn has to settle, counted rather than listed."""
    turn_on = _turn_on(on)
    ending = expiring_contracts(connection, today=on, days=max(1, (turn_on - on).days))
    deposits, deposit_count = _deposits_to_return(connection, turn_on, on)
    return SeasonTurn(
        on=on,
        turn_on=turn_on,
        contracts_ending=len(ending),
        billed_last_season=Money.sum(row.billed_last_season for row in ending),
        deposits_to_return=deposits,
        deposits_held_for=deposit_count,
        agreements_after=_agreements_after(connection, turn_on, days),
        meters_unread=_meters_unread(connection, on, turn_on),
        renewals_drafted=sum(1 for row in ending if row.renewal_drafted),
    )


def turn_window(on: date, days: int = 7) -> DateRange:
    """The week the turn falls in, for the reports that want a period rather than a day."""
    turn_on = _turn_on(on)
    return DateRange(turn_on, turn_on + timedelta(days=days))
