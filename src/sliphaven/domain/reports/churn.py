"""Owners who left when their contract ended, and what left with them.

A marina grows by keeping the boats it has. This is the other half of the renewals list: contracts
that ended inside the window and were not followed by another one for the same boat, with what the
berth billed last season, so the office can see what leaving costs rather than counting boats.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, text

_ENDED = (
    "SELECT c.id AS contract_id, c.agreed_end AS end_date, o.name AS owner_name, "
    "b.code AS berth_code, "
    "       coalesce((SELECT sum(i.total_cents-i.credited_cents) FROM balances i "
    "                  WHERE i.subject_kind = 'contract' AND i.subject_id = c.id "
    "                    ), 0) AS billed, "
    "       EXISTS (SELECT 1 FROM contracts n WHERE n.vessel_id = c.vessel_id AND n.id <> c.id "
    "                 AND n.start_date >= c.agreed_end) AS renewed "
    "FROM (SELECT * FROM contract_terms WHERE ? BETWEEN since AND until_day) c "
    "JOIN owners o ON o.id = c.owner_id "
    "JOIN berths b ON b.id = c.berth_id "
    "WHERE c.agreed_end >= ? AND c.agreed_end < ? "
    "ORDER BY c.agreed_end, o.name"
)


@dataclass(frozen=True, slots=True)
class DepartedOwner:
    """One contract that ended and the boat that did not come back."""

    contract_id: str
    owner_name: str
    berth_code: str
    ended_on: date
    billed: Money

    def days_since(self, on: date) -> int:
        return max(0, (on - self.ended_on).days)


@dataclass(frozen=True, slots=True)
class ChurnReport:
    period: DateRange
    rows: tuple[DepartedOwner, ...]
    ended: int

    @property
    def left(self) -> Money:
        """What the berths that were given up billed while they were here."""
        return Money.sum(row.billed for row in self.rows)

    @property
    def rate(self) -> Decimal:
        """The share of the contracts that ended in the window that were not renewed."""
        if self.ended <= 0:
            return Decimal(0)
        return (Decimal(len(self.rows)) / Decimal(self.ended)).quantize(Decimal("0.001"))


def build_churn_report(
    connection: sqlite3.Connection, period: DateRange, *, grace_days: int = 0
) -> ChurnReport:
    """Contracts that ended in the window with no later contract for the same boat.

    ``grace_days`` gives a renewal a few days to be drafted after the old contract ends, which is
    what the office actually does when the paperwork runs late.
    """
    rows = movements(
        connection,
        _ENDED,
        through=period.end - timedelta(days=1),
        params=(
            (period.end - timedelta(days=1)).isoformat(),
            period.start.isoformat(),
            period.end.isoformat(),
        ),
    )
    departed: list[DepartedOwner] = []
    for row in rows:
        if bool(row["renewed"]):
            continue
        ended = date.fromisoformat(text(row, "end_date"))
        departed.append(
            DepartedOwner(
                contract_id=text(row, "contract_id"),
                owner_name=text(row, "owner_name"),
                berth_code=text(row, "berth_code"),
                ended_on=ended,
                billed=Money(integer(row, "billed")),
            )
        )
    if grace_days > 0:
        departed = [
            row
            for row in departed
            if not _came_back(connection, row.contract_id, row.ended_on, grace_days)
        ]
    departed.sort(key=lambda row: (-row.billed.cents, row.ended_on))
    return ChurnReport(period=period, rows=tuple(departed), ended=len(rows))


def _came_back(
    connection: sqlite3.Connection, contract_id: str, ended_on: date, grace_days: int
) -> bool:
    """True when the same boat took another contract inside the grace period."""
    row = connection.execute(
        "SELECT 1 FROM contracts n JOIN contracts c ON c.vessel_id = n.vessel_id "
        "WHERE c.id = ? AND n.id <> c.id AND n.start_date >= ? AND n.start_date < ? LIMIT 1",
        (contract_id, ended_on.isoformat(), (ended_on + timedelta(days=grace_days)).isoformat()),
    ).fetchone()
    return row is not None
