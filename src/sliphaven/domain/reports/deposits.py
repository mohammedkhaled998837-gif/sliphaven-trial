"""What the marina is holding for its owners.

The number an office needs before it closes the season: whose money is still in
the account and how much of it. It is read from the deposit movements, so it
agrees with the liability the ledger carries rather than being a second guess.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class HeldDeposit:
    contract_id: str
    owner_id: str
    owner_name: str
    berth_code: str
    agreed: Money
    held: Money
    ended_on: date | None = None

    def days_held_past_the_end(self, on: date) -> int:
        """How long the money has been held after the berth was given up."""
        if self.ended_on is None:
            return 0
        return max(0, (on - self.ended_on).days)


def deposits_held(connection: sqlite3.Connection, *, on: date | None = None) -> list[HeldDeposit]:
    """Every contract still holding money, largest holding first."""
    rows = movements(
        connection,
        """
        SELECT c.id AS contract_id, o.id AS owner_id, o.name AS owner_name, b.code AS berth_code,
               c.deposit_cents AS agreed,
               coalesce(t.agreed_end,c.end_date) AS ended_on,
               coalesce(sum(d.change_cents),0) AS held
          FROM contracts c LEFT JOIN contract_terms t ON t.id=c.id
            AND ? BETWEEN t.since AND t.until_day
          JOIN owners o ON o.id = coalesce((SELECT seller FROM ownership_changes t
                WHERE t.contract_id=c.id AND t.day>? ORDER BY t.seq LIMIT 1),c.owner_id)
          JOIN berths b ON b.id = c.berth_id
          LEFT JOIN deposit_moves d ON d.contract_id = c.id
         GROUP BY c.id
        HAVING held <> 0
         ORDER BY held DESC, o.name
        """,
        through=on,
        params=((on or date.max).isoformat(),) * 2,
    )
    return [
        HeldDeposit(
            contract_id=text(row, "contract_id"),
            owner_id=text(row, "owner_id"),
            owner_name=text(row, "owner_name"),
            berth_code=text(row, "berth_code"),
            agreed=Money(integer(row, "agreed")),
            ended_on=None
            if opt_text(row, "ended_on") is None
            else date.fromisoformat(opt_text(row, "ended_on") or ""),
            held=Money(integer(row, "held")),
        )
        for row in rows
    ]


def deposits_kept_too_long(
    connection: sqlite3.Connection, *, on: date, grace_days: int = 30
) -> list[HeldDeposit]:
    """Money still held for a berth that was given up more than a grace period ago.

    A deposit is the owner's money. Holding it past the season it was taken for is how
    an office ends up owing somebody money it has already spent, so the report names
    the ones that have been held too long rather than leaving it to memory.
    """
    kept = [
        held
        for held in deposits_held(connection, on=on)
        if held.days_held_past_the_end(on) > grace_days
    ]
    kept.sort(key=lambda held: (-held.days_held_past_the_end(on), held.owner_name))
    return kept
