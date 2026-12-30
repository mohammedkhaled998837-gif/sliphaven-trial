"""Owners who are behind on the rent while the marina is holding their deposit.

A deposit is the owner's money sitting in the marina's account, and a contract three months behind
is exactly the case it was taken for. Applying it settles the berth without sending cash back and
chasing the balance in the same week, but nobody thinks of it while reading an arrears list. This
report is that list read against the deposits: who owes, how much is held, and how far it goes.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.store.repositories.common import text


@dataclass(frozen=True, slots=True)
class CoveredAccount:
    """One contract that owes money while a deposit is held against it."""

    contract_id: str
    owner_id: str
    owner_name: str
    berth_code: str
    held: Money
    owed: Money

    @property
    def covers(self) -> Money:
        """What of the arrears the deposit would settle today."""
        return self.held if self.held < self.owed else self.owed

    @property
    def shortfall(self) -> Money:
        """What would still be owed once the deposit was applied."""
        return self.owed - self.covers

    @property
    def covers_in_full(self) -> bool:
        return self.covers == self.owed

    @property
    def cover_share(self) -> Decimal:
        """How much of the arrears the deposit covers, as a fraction of one."""
        if self.owed.is_zero:
            return Decimal(0)
        return (Decimal(self.covers.cents) / Decimal(self.owed.cents)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class DepositCoverReport:
    on: date
    rows: tuple[CoveredAccount, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def owed(self) -> Money:
        return Money.sum(row.owed for row in self.rows)

    @property
    def covered(self) -> Money:
        return Money.sum(row.covers for row in self.rows)

    @property
    def shortfall(self) -> Money:
        return Money.sum(row.shortfall for row in self.rows)

    @property
    def settled_in_full(self) -> tuple[CoveredAccount, ...]:
        return tuple(row for row in self.rows if row.covers_in_full)


def _held_by_contract(connection: sqlite3.Connection) -> dict[str, int]:
    """What is still held on each contract, in cents, from the deposit movements."""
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


def _owed_by_contract(connection: sqlite3.Connection) -> dict[str, int]:
    """What each contract's issued invoices still owe, in cents."""
    rows = connection.execute(
        """
        SELECT subject_id, SUM(total_cents - paid_cents) AS owed
          FROM invoices
         WHERE status = 'issued' AND subject_kind = 'contract'
         GROUP BY subject_id
        """
    ).fetchall()
    return {text(row, "subject_id"): int(row["owed"]) for row in rows}


def build_deposit_cover(
    connection: sqlite3.Connection, *, on: date, only_covered: bool = False
) -> DepositCoverReport:
    """Every running contract that owes money while a deposit is held, largest debt first."""
    held = _held_by_contract(connection)
    owed = _owed_by_contract(connection)
    candidates = sorted(
        (
            (contract_id, cents)
            for contract_id, cents in owed.items()
            if cents > 0 and held.get(contract_id, 0) > 0
        ),
        key=lambda pair: -pair[1],
    )
    if not candidates:
        return DepositCoverReport(on=on, rows=())
    accounts = {
        text(row, "id"): row
        for row in connection.execute(
            """
            SELECT c.id AS id, c.owner_id AS owner_id, o.name AS owner_name, b.code AS berth_code
              FROM contracts c
              JOIN owners o ON o.id = c.owner_id
              JOIN berths b ON b.id = c.berth_id
             WHERE c.status IN ('active', 'suspended')
            """
        ).fetchall()
    }
    rows: list[CoveredAccount] = []
    for contract_id, cents in candidates:
        found = accounts.get(contract_id)
        if found is None:
            continue
        account = CoveredAccount(
            contract_id=contract_id,
            owner_id=text(found, "owner_id"),
            owner_name=text(found, "owner_name"),
            berth_code=text(found, "berth_code"),
            held=Money(held[contract_id]),
            owed=Money(cents),
        )
        if only_covered and not account.covers_in_full:
            continue
        rows.append(account)
    return DepositCoverReport(on=on, rows=tuple(rows))
