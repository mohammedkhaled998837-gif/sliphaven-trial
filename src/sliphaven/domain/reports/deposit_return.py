"""Deposits the marina is still holding on contracts that have ended.

A deposit is the owner's money, and a contract whose season has ended is a deposit that should have
gone back. Closing a contract gives it back, so the ones that show up here are the contracts nobody
closed: the boat left, the file stayed open, and the marina carries somebody else's money into the
next season. This report is that list, oldest first, with how long it has been held.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class UnreturnedDeposit:
    """A contract that has ended with money still held against it."""

    contract_id: str
    owner_id: str
    owner_name: str
    berth_code: str
    ended_on: date
    held: Money
    status: str
    days_held: int

    @property
    def over_a_season(self) -> bool:
        """Whether the marina has held it longer than a season, which is worth a phone call."""
        return self.days_held > 180


@dataclass(frozen=True, slots=True)
class DepositReturnReport:
    on: date
    rows: tuple[UnreturnedDeposit, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def held(self) -> Money:
        return Money.sum(row.held for row in self.rows)

    def older_than(self, days: int) -> tuple[UnreturnedDeposit, ...]:
        """The deposits held past a stretch of days, which are the ones worth ringing about."""
        return tuple(row for row in self.rows if row.days_held > days)

    def by_owner(self) -> dict[str, int]:
        """What each owner is owed back, largest first."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.owner_name] = totals.get(row.owner_name, 0) + row.held.cents
        return dict(sorted(totals.items(), key=lambda pair: -pair[1]))


def _held(connection: sqlite3.Connection) -> dict[str, int]:
    """What is still held on each contract, in cents."""
    rows = connection.execute(
        """
        SELECT contract_id, SUM(
                   CASE kind WHEN 'received' THEN amount_cents
                             WHEN 'restored' THEN amount_cents
                             ELSE -amount_cents END
               ) AS held
          FROM deposits
         GROUP BY contract_id
        """
    ).fetchall()
    return {text(row, "contract_id"): int(row["held"]) for row in rows}


def build_deposit_return(connection: sqlite3.Connection, *, on: date) -> DepositReturnReport:
    """Every ended contract still holding a deposit, the longest held first."""
    held = _held(connection)
    if not held:
        return DepositReturnReport(on=on, rows=())
    rows = connection.execute(
        """
        SELECT c.id AS contract_id, c.owner_id AS owner_id, o.name AS owner_name,
               b.code AS berth_code, c.end_date AS ended_on, c.status AS status
          FROM contracts c
          JOIN owners o ON o.id = c.owner_id
          JOIN berths b ON b.id = c.berth_id
         WHERE c.status = 'terminated' OR c.end_date <= ?
         ORDER BY c.end_date
        """,
        (on.isoformat(),),
    ).fetchall()
    found = []
    for row in rows:
        cents = held.get(text(row, "contract_id"), 0)
        if cents <= 0:
            continue
        ended_on = date.fromisoformat(text(row, "ended_on"))
        found.append(
            UnreturnedDeposit(
                contract_id=text(row, "contract_id"),
                owner_id=text(row, "owner_id"),
                owner_name=text(row, "owner_name"),
                berth_code=text(row, "berth_code"),
                ended_on=ended_on,
                held=Money(cents),
                status=text(row, "status"),
                days_held=(on - ended_on).days,
            )
        )
    return DepositReturnReport(
        on=on, rows=tuple(sorted(found, key=lambda item: (-item.days_held, item.owner_name)))
    )
