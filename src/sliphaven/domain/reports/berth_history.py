"""One berth's seasons, oldest first.

A berth is the unit the marina actually prices and sells, and its history is what a re-pricing
argument is made of: who had it, what they were charged, what they paid, and whether the boat came
back. `berth show` says what is on it now; this says what it has been.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from sliphaven.clock import Clock
from sliphaven.money import Money
from sliphaven.spec.entities import Berth
from sliphaven.spec.enums import Season
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.common import integer, opt_text, text


@dataclass(frozen=True, slots=True)
class BerthSeason:
    """One contract on a berth, with what it billed and what came in."""

    contract_id: str
    season: Season
    owner_name: str
    vessel_name: str
    starts_on: str
    ends_on: str
    billed: Money
    settled: Money
    outstanding: Money

    @property
    def collected_share(self) -> Decimal:
        if self.billed.cents == 0:
            return Decimal(0)
        return (Decimal(self.settled.cents) / Decimal(self.billed.cents)).quantize(Decimal("0.001"))


@dataclass(frozen=True, slots=True)
class BerthHistory:
    berth: Berth
    seasons: tuple[BerthSeason, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(row.billed for row in self.seasons)

    @property
    def outstanding(self) -> Money:
        return Money.sum(row.outstanding for row in self.seasons)

    @property
    def owners(self) -> tuple[str, ...]:
        """The owners who have held the berth, in the order they had it."""
        seen: list[str] = []
        for row in self.seasons:
            if row.owner_name not in seen:
                seen.append(row.owner_name)
        return tuple(seen)


_HISTORY = (
    "SELECT c.id AS contract_id, c.season, c.start_date, c.end_date, "
    "       o.name AS owner_name, v.name AS vessel_name, "
    "       coalesce(sum(CASE WHEN i.status = 'issued' THEN i.total_cents END), 0) AS billed, "
    "       coalesce(sum(CASE WHEN i.status = 'issued' THEN i.paid_cents + i.credited_cents "
    "                    END), 0) AS settled, "
    "       coalesce(sum(CASE WHEN i.status = 'issued' THEN i.total_cents - i.paid_cents "
    "                    - i.credited_cents - i.written_off_cents END), 0) AS outstanding "
    "FROM contracts c "
    "JOIN owners o ON o.id = c.owner_id "
    "JOIN vessels v ON v.id = c.vessel_id "
    "LEFT JOIN invoices i ON i.subject_kind = 'contract' AND i.subject_id = c.id "
    "WHERE c.berth_id = ? "
    "GROUP BY c.id, c.season, c.start_date, c.end_date, o.name, v.name "
    "ORDER BY c.start_date"
)


def build_berth_history(
    connection: sqlite3.Connection, clock: Clock, berth_id: str
) -> BerthHistory:
    """Every contract that has sat on a berth, oldest first, with its money."""
    berth = BerthRepository(connection, clock).get(berth_id)
    rows = connection.execute(_HISTORY, (berth.id,)).fetchall()
    return BerthHistory(
        berth=berth,
        seasons=tuple(
            BerthSeason(
                contract_id=text(row, "contract_id"),
                season=Season.parse(text(row, "season")),
                owner_name=text(row, "owner_name"),
                vessel_name=opt_text(row, "vessel_name") or "-",
                starts_on=text(row, "start_date"),
                ends_on=text(row, "end_date"),
                billed=Money(integer(row, "billed")),
                settled=Money(integer(row, "settled")),
                outstanding=Money(integer(row, "outstanding")),
            )
            for row in rows
        ),
    )
