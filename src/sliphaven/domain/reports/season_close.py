"""The contracts ending this season, and what still has to be done on each.

Closing a contract is not a date passing: the last month has to be billed, the meter read, the
balance cleared, the deposit given back, and the boat still has to be insured for the days it is on
the berth. The office finds out which of those it forgot when the owner rings in October. This
report is the checklist, per contract, with the blockers named.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.store.repositories.common import opt_text, text

#: A season is longer than this; a window past it is the whole book.
LONGEST_WINDOW = 200


@dataclass(frozen=True, slots=True)
class Closing:
    """One contract on its way out, and what is still open on it."""

    contract_id: str
    owner_id: str
    owner_name: str
    berth_code: str
    ends_on: date
    balance: Money
    deposit: Money
    insured_until: date | None

    @property
    def blockers(self) -> tuple[str, ...]:
        """Everything that would stop this contract closing cleanly today."""
        found = []
        if not self.balance.is_zero:
            found.append("balance outstanding")
        if not self.deposit.is_zero:
            found.append("deposit still held")
        if self.insured_until is None:
            found.append("no insurance on file")
        elif self.insured_until < self.ends_on:
            found.append("insurance lapses before the contract ends")
        return tuple(found)

    @property
    def ready(self) -> bool:
        return not self.blockers


@dataclass(frozen=True, slots=True)
class SeasonClose:
    on: date
    window_days: int
    rows: tuple[Closing, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def ready(self) -> tuple[Closing, ...]:
        return tuple(row for row in self.rows if row.ready)

    @property
    def blocked(self) -> tuple[Closing, ...]:
        return tuple(row for row in self.rows if not row.ready)

    @property
    def held(self) -> Money:
        return Money.sum(row.deposit for row in self.rows)

    @property
    def owed(self) -> Money:
        return Money.sum(row.balance for row in self.rows)

    def by_blocker(self) -> dict[str, int]:
        """How many contracts each blocker is holding up."""
        totals: dict[str, int] = {}
        for row in self.rows:
            for blocker in row.blockers:
                totals[blocker] = totals.get(blocker, 0) + 1
        return dict(sorted(totals.items(), key=lambda pair: (-pair[1], pair[0])))


def _money_by_contract(connection: sqlite3.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """What each contract's invoices still owe, and what is still held against it."""
    owed = {
        text(row, "subject_id"): int(row["cents"])
        for row in connection.execute(
            """
            SELECT subject_id, SUM(total_cents - paid_cents) AS cents
              FROM invoices
             WHERE status = 'issued' AND subject_kind = 'contract'
             GROUP BY subject_id
            """
        ).fetchall()
    }
    held = {
        text(row, "contract_id"): int(row["cents"])
        for row in connection.execute(
            """
            SELECT contract_id, SUM(
                       CASE kind WHEN 'received' THEN amount_cents
                                 WHEN 'restored' THEN amount_cents
                                 ELSE -amount_cents END
                   ) AS cents
              FROM deposits
             GROUP BY contract_id
            """
        ).fetchall()
    }
    return owed, held


def build_season_close(
    connection: sqlite3.Connection, *, on: date, window_days: int = 120
) -> SeasonClose:
    """Every contract ending inside the window, with the blockers on each."""
    if window_days < 1 or window_days > LONGEST_WINDOW:
        raise ValidationError(
            "a closing window runs from one day to a season",
            given=window_days,
            longest=LONGEST_WINDOW,
        )
    horizon = on + timedelta(days=window_days)
    rows = connection.execute(
        """
        SELECT c.id AS contract_id, c.owner_id AS owner_id, o.name AS owner_name,
               b.code AS berth_code, c.end_date AS ends_on, c.vessel_id AS vessel_id
          FROM contracts c
          JOIN owners o ON o.id = c.owner_id
          JOIN berths b ON b.id = c.berth_id
         WHERE c.status IN ('active', 'suspended')
           AND c.end_date > ? AND c.end_date <= ?
         ORDER BY c.end_date, o.name
        """,
        (on.isoformat(), horizon.isoformat()),
    ).fetchall()
    owed, held = _money_by_contract(connection)
    cover = {
        text(row, "vessel_id"): date.fromisoformat(text(row, "expires_on"))
        for row in connection.execute(
            "SELECT vessel_id, expires_on FROM vessel_documents WHERE kind = 'insurance'"
        ).fetchall()
    }
    found = tuple(
        Closing(
            contract_id=text(row, "contract_id"),
            owner_id=text(row, "owner_id"),
            owner_name=text(row, "owner_name"),
            berth_code=text(row, "berth_code"),
            ends_on=date.fromisoformat(text(row, "ends_on")),
            balance=Money(max(owed.get(text(row, "contract_id"), 0), 0)),
            deposit=Money(max(held.get(text(row, "contract_id"), 0), 0)),
            insured_until=cover.get(text(row, "vessel_id")),
        )
        for row in rows
    )
    return SeasonClose(on=on, window_days=window_days, rows=found)


def next_unread_berths(connection: sqlite3.Connection, *, on: date) -> list[str]:
    """Berths whose last meter reading is more than a month old, which closing a contract needs."""
    rows = connection.execute(
        """
        SELECT b.code AS code, MAX(r.read_on) AS last_read
          FROM berths b
          LEFT JOIN meter_readings r ON r.berth_id = b.id
         GROUP BY b.id, b.code
         ORDER BY b.code
        """
    ).fetchall()
    stale = []
    for row in rows:
        last = opt_text(row, "last_read")
        if last is None or (on - date.fromisoformat(last)).days > 31:
            stale.append(text(row, "code"))
    return stale
