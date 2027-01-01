"""Contracts that end soon, and whether next season is already drafted.

The office works this list in the weeks before a season turns: every running
contract that ends inside the window, who it belongs to, what the marina is still
holding for it, and whether a renewal has been drafted yet. A row with no renewal
is the one to chase.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.spec.enums import ContractStatus
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class ExpiringContract:
    contract_id: str
    owner_name: str
    berth_code: str
    ends_on: date
    days_left: int
    deposit_held: Money
    outstanding: Money
    renewal_drafted: bool
    billed_last_season: Money = field(default_factory=Money.zero)

    @property
    def at_risk(self) -> Money:
        """What the marina stops earning if this berth is not renewed, at last season's rate."""
        return self.billed_last_season


def expiring_contracts(
    connection: sqlite3.Connection,
    *,
    today: date,
    days: int,
) -> list[ExpiringContract]:
    """Running contracts that end within ``days``, soonest first."""
    rows = movements(
        connection,
        """
        SELECT c.id AS contract_id, c.vessel_id, c.agreed_end AS end_date,
               o.name AS owner_name, b.code AS berth_code,
               coalesce((SELECT sum(CASE d.kind WHEN 'received' THEN d.amount_cents
                                         WHEN 'restored' THEN d.amount_cents
                                         ELSE -d.amount_cents END)
                           FROM deposits d WHERE d.contract_id=c.id AND d.moved_on<=?), 0) AS held,
               coalesce((SELECT sum(i.total_cents - i.paid_cents - i.credited_cents
                                    - i.written_off_cents)
                           FROM balances i
                          WHERE i.subject_kind = 'contract' AND i.subject_id = c.id
                            ), 0) AS outstanding,
               coalesce((SELECT sum(i.total_cents) FROM balances i
                          WHERE i.subject_kind = 'contract' AND i.subject_id = c.id
                            ), 0) AS billed,
               EXISTS (SELECT 1 FROM contracts n
                        WHERE n.vessel_id = c.vessel_id AND n.status = ?
                          AND n.id <> c.id) AS renewed
          FROM (SELECT * FROM contract_terms WHERE ? BETWEEN since AND until_day) c
          JOIN owners o ON o.id = c.owner_id
          JOIN berths b ON b.id = c.berth_id
         WHERE c.agreed_end >= ? AND c.agreed_end <= ?
         ORDER BY c.agreed_end, o.name
        """,
        through=today,
        params=(
            today.isoformat(),
            ContractStatus.DRAFT.value,
            today.isoformat(),
            today.isoformat(),
            (today + timedelta(days=days)).isoformat(),
        ),
    )
    return [
        ExpiringContract(
            contract_id=text(row, "contract_id"),
            owner_name=text(row, "owner_name"),
            berth_code=text(row, "berth_code"),
            ends_on=date.fromisoformat(text(row, "end_date")),
            days_left=(date.fromisoformat(text(row, "end_date")) - today).days,
            deposit_held=Money(integer(row, "held")),
            outstanding=Money(integer(row, "outstanding")),
            renewal_drafted=bool(row["renewed"]),
            billed_last_season=Money(integer(row, "billed")),
        )
        for row in rows
    ]


def revenue_at_risk(rows: list[ExpiringContract]) -> Money:
    """What the expiring berths billed last season, which is what renewal has to defend.

    The renewals list says who to chase; this says what chasing them is worth. A berth that
    billed nothing last season is not at risk in the same way, and the office can tell the two
    apart before it spends a week on the phone.
    """
    return Money.sum(row.at_risk for row in rows)


@dataclass(frozen=True, slots=True)
class RenewalValueRow:
    """One expiring contract priced at next season's tariff against what it billed."""

    contract_id: str
    owner_name: str
    berth_code: str
    ends_on: date
    billed_last_season: Money
    next_season: Money
    renewal_drafted: bool
    blockers: tuple[str, ...] = ()

    @property
    def difference(self) -> Money:
        """What the marina gains or loses by renewing at the tariff in force."""
        return self.next_season - self.billed_last_season


@dataclass(frozen=True, slots=True)
class RenewalValueReport:
    rows: tuple[RenewalValueRow, ...]

    @property
    def last_season(self) -> Money:
        return Money.sum(row.billed_last_season for row in self.rows)

    @property
    def next_season(self) -> Money:
        return Money.sum(row.next_season for row in self.rows)

    @property
    def difference(self) -> Money:
        return self.next_season - self.last_season

    @property
    def blocked(self) -> tuple[RenewalValueRow, ...]:
        return tuple(row for row in self.rows if row.blockers)


def renewal_value(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    today: date,
    days: int,
) -> RenewalValueReport:
    """What the contracts ending inside the window are worth next season.

    A renewal at the tariff in force is not the same money as last season, and the difference is
    the thing the office is actually deciding when it re-prices a dock. A contract that cannot be
    renewed is kept in the list with its reasons rather than dropped.
    """
    from sliphaven.domain.renewal import quote_renewal

    priced: list[RenewalValueRow] = []
    for row in expiring_contracts(connection, today=today, days=days):
        try:
            quote = quote_renewal(connection, clock, row.contract_id)
        except (RuleViolation, ValidationError) as refused:
            priced.append(
                RenewalValueRow(
                    contract_id=row.contract_id,
                    owner_name=row.owner_name,
                    berth_code=row.berth_code,
                    ends_on=row.ends_on,
                    billed_last_season=row.billed_last_season,
                    next_season=Money.zero(),
                    renewal_drafted=row.renewal_drafted,
                    blockers=(refused.message,),
                )
            )
            continue
        priced.append(
            RenewalValueRow(
                contract_id=row.contract_id,
                owner_name=row.owner_name,
                berth_code=row.berth_code,
                ends_on=row.ends_on,
                billed_last_season=row.billed_last_season,
                next_season=quote.total,
                renewal_drafted=row.renewal_drafted,
                blockers=quote.blockers,
            )
        )
    priced.sort(key=lambda found: (-found.difference.cents, found.ends_on))
    return RenewalValueReport(rows=tuple(priced))
