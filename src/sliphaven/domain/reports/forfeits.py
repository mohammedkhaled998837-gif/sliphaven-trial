"""What the marina kept out of deposits, and what it said it was for.

A forfeit is revenue with a story attached: a cleat somebody broke, a key somebody lost,
a bill nobody paid. The office needs the list before an owner argues about it and before
the season is closed, and it needs the reasons grouped, because a marina that keeps
deposits for the same reason every month is telling itself something about its berths.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, opt_text, text
from sliphaven.store.repositories.deposits import KIND_FORFEITED


@dataclass(frozen=True, slots=True)
class KeptDeposit:
    """One deposit the marina kept, and why."""

    contract_id: str
    owner_name: str
    berth_code: str
    amount: Money
    reason: str
    moved_on: date


@dataclass(frozen=True, slots=True)
class ForfeitReport:
    period: DateRange
    rows: tuple[KeptDeposit, ...]

    @property
    def total(self) -> Money:
        return Money.sum(row.amount for row in self.rows)

    @property
    def owners(self) -> int:
        """How many owners lost money to a forfeit in the window."""
        return len({row.contract_id for row in self.rows})

    def by_reason(self) -> dict[str, Money]:
        """What each reason came to, largest first, so a repeat offender shows up."""
        totals: dict[str, Money] = {}
        for row in self.rows:
            totals[row.reason] = totals.get(row.reason, Money.zero()) + row.amount
        return dict(sorted(totals.items(), key=lambda item: (-item[1].cents, item[0])))


def build_forfeits(connection: sqlite3.Connection, period: DateRange) -> ForfeitReport:
    """Read the deposits kept inside a window, newest first."""
    rows = connection.execute(
        """
        SELECT d.contract_id, o.name AS owner_name, b.code AS berth_code,
               d.amount_cents, d.reason, d.moved_on
          FROM deposits d
          JOIN contracts c ON c.id = d.contract_id
          JOIN owners o ON o.id = c.owner_id
          JOIN berths b ON b.id = c.berth_id
         WHERE d.kind = ?
           AND d.moved_on BETWEEN ? AND ?
         ORDER BY d.moved_on DESC, o.name
        """,
        (KIND_FORFEITED, period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    return ForfeitReport(
        period=period,
        rows=tuple(
            KeptDeposit(
                contract_id=text(row, "contract_id"),
                owner_name=text(row, "owner_name"),
                berth_code=text(row, "berth_code"),
                amount=Money(integer(row, "amount_cents")),
                reason=opt_text(row, "reason") or "no reason recorded",
                moved_on=date.fromisoformat(text(row, "moved_on")),
            )
            for row in rows
        ),
    )
