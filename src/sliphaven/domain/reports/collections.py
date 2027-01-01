"""Monthly changes to receivables by owner and dock.

Charges less cash, credits and write-offs equal the change in debt. Refunds and
reversals reduce collections in the window when the cash was returned.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sliphaven.domain.reports.series import month_windows
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.store.money_days import movements
from sliphaven.store.repositories.common import integer, text


@dataclass(frozen=True, slots=True)
class Collections:
    """One month's billing, and every way it has been settled so far."""

    period: DateRange
    billed: Money
    late_fees: Money
    collected: Money
    credited: Money
    written_off: Money
    still_owed: Money
    refunded: Money = field(default_factory=Money.zero)

    @property
    def charged(self) -> Money:
        """What the invoices for that month came to, fees included."""
        return self.billed + self.late_fees

    @property
    def settled(self) -> Money:
        """Everything that has reduced or discharged those invoices."""
        return self.collected + self.credited + self.written_off + self.still_owed

    @property
    def balances(self) -> bool:
        """True when every cent charged is accounted for."""
        return self.charged == self.settled

    @property
    def collected_share(self) -> Decimal:
        """The fraction of the billing that arrived as money, 0 when nothing was billed."""
        if self.charged.is_zero:
            return Decimal(0)
        return Decimal(self.collected.cents) / Decimal(self.charged.cents)


def build_collections(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> Collections:
    """Charges and settlements posted in the window, through the optional cutoff."""
    rows = movements(connection, "SELECT * FROM balances", period, through=as_of)

    def total(column: str) -> Money:
        return Money(sum(integer(row, column) for row in rows))

    return Collections(
        period=period,
        billed=total("total_cents") - total("fees"),
        late_fees=total("fees"),
        collected=total("paid_cents"),
        credited=total("credited_cents"),
        written_off=total("written_off_cents"),
        refunded=total("refunded"),
        still_owed=total("outstanding"),
    )


def build_collection_series(
    connection: sqlite3.Connection, *, ending: DateRange, months: int
) -> tuple[Collections, ...]:
    """The same report for a run of months, oldest first, ending with ``ending``.

    A single month answers "how did that billing do"; a run of them shows whether
    collection is getting slower, which one month cannot say.
    """
    return tuple(
        build_collections(connection, window) for window in month_windows(months, ending=ending)
    )


@dataclass(frozen=True, slots=True)
class CollectionTotals:
    """The series added up, which is what a season's collection came to."""

    months: tuple[Collections, ...]

    @property
    def billed(self) -> Money:
        return Money.sum(found.billed for found in self.months)

    @property
    def late_fees(self) -> Money:
        return Money.sum(found.late_fees for found in self.months)

    @property
    def collected(self) -> Money:
        return Money.sum(found.collected for found in self.months)

    @property
    def credited(self) -> Money:
        return Money.sum(found.credited for found in self.months)

    @property
    def written_off(self) -> Money:
        return Money.sum(found.written_off for found in self.months)

    @property
    def still_owed(self) -> Money:
        return Money.sum(found.still_owed for found in self.months)

    @property
    def balances(self) -> bool:
        """True when every month balances, which is the only way the total can."""
        return all(found.balances for found in self.months)

    @property
    def collected_share(self) -> Decimal:
        charged = self.billed + self.late_fees
        if charged.is_zero:
            return Decimal(0)
        return Decimal(self.collected.cents) / Decimal(charged.cents)


@dataclass(frozen=True, slots=True)
class OwnerCollection:
    """One owner's part of a month's billing."""

    owner_name: str
    billed: Money
    late_fees: Money
    collected: Money
    credited: Money
    written_off: Money
    still_owed: Money

    @property
    def charged(self) -> Money:
        return self.billed + self.late_fees

    @property
    def settled(self) -> Money:
        return self.collected + self.credited + self.written_off + self.still_owed

    @property
    def balances(self) -> bool:
        return self.charged == self.settled


def collections_by_owner(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> tuple[OwnerCollection, ...]:
    """The month's billing split by owner, largest amount still owed first.

    One query rather than one per owner: the parts have to add up to the month's
    total, and separate queries can drift apart when a row moves between them. With
    ``as_of`` the settlements recorded after that day are added back to the balance,
    which is how a month-end position is read without rewriting the invoice totals.
    """
    rows = movements(
        connection,
        """SELECT o.name owner_name, sum(total_cents-fees) billed,sum(fees) late_fees,
       sum(paid_cents) collected,sum(credited_cents) credited,sum(written_off_cents) written_off,
       sum(outstanding) still_owed FROM balances i JOIN owners o ON o.id=i.owner_id
       GROUP BY o.id ORDER BY o.name""",
        period,
        through=as_of,
    )
    found = [
        OwnerCollection(
            owner_name=text(row, "owner_name"),
            billed=Money(integer(row, "billed")),
            late_fees=Money(integer(row, "late_fees")),
            collected=Money(integer(row, "collected")),
            credited=Money(integer(row, "credited")),
            written_off=Money(integer(row, "written_off")),
            still_owed=Money(integer(row, "still_owed")),
        )
        for row in rows
    ]
    return tuple(sorted(found, key=lambda owner: -owner.still_owed.cents))


@dataclass(frozen=True, slots=True)
class DockCollection:
    """One dock's part of a month's billing, so a marina can see which pontoon earns."""

    dock_name: str
    invoices: int
    billed: Money
    collected: Money
    still_owed: Money


def collections_by_dock(
    connection: sqlite3.Connection, period: DateRange, *, as_of: date | None = None
) -> tuple[DockCollection, ...]:
    """The month's billing split by dock, largest amount still owed first.

    A marina prices by dock and repairs by dock, so the money has to be readable that way too.
    The rows add up to the month's total because they come from one query over the same lines
    the owner split uses.
    """
    rows = movements(
        connection,
        """SELECT d.name dock_name, count(*) invoices,sum(total_cents) billed,
       sum(paid_cents) collected,sum(outstanding) still_owed FROM balances i
       JOIN berths b ON b.id=i.berth_id JOIN docks d ON d.id=b.dock_id
       GROUP BY d.id ORDER BY d.name""",
        period,
        through=as_of,
    )
    found = [
        DockCollection(
            dock_name=text(row, "dock_name"),
            invoices=integer(row, "invoices"),
            billed=Money(integer(row, "billed")),
            collected=Money(integer(row, "collected")),
            still_owed=Money(integer(row, "still_owed")),
        )
        for row in rows
    ]
    return tuple(sorted(found, key=lambda dock: -dock.still_owed.cents))


def dock_collection_series(
    connection: sqlite3.Connection, *, ending: DateRange, months: int
) -> list[tuple[str, tuple[DockCollection, ...]]]:
    """The dock split repeated backwards from a month, oldest first.

    One month answers which pontoon owed what; the series answers whether a pontoon is getting
    worse. Each month is read from its own period bounds, so a month with no invoice shows as a
    month with no rows rather than borrowing its neighbour's.
    """

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[DateRange] = []
    for _ in range(months):
        wanted.append(month_bounds(year, month))
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    return [
        (period.start.strftime("%Y-%m"), collections_by_dock(connection, period))
        for period in wanted
    ]
