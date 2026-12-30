"""The deposits that moved in a month, and where the balance ended.

The office is asked two questions about deposits at the end of a month: what did the marina
take in and give back, and what is it holding now. Both are answered from the movements
themselves, so the closing figure is the opening one plus what moved rather than a second
count of the same money.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.domain.reports.series import month_windows
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.common import integer, text
from sliphaven.store.repositories.deposits import (
    KIND_FORFEITED,
    KIND_RECEIVED,
    KIND_REFUNDED,
    KIND_RESTORED,
    SIGN_BY_KIND,
)

#: The kinds in the order an office reads a statement: money in, money back, money kept.
KIND_ORDER: tuple[str, ...] = (KIND_RECEIVED, KIND_REFUNDED, KIND_FORFEITED, KIND_RESTORED)


@dataclass(frozen=True, slots=True)
class DepositFlow:
    """What each kind of deposit movement came to inside a window."""

    period: DateRange
    by_kind: dict[str, Money]
    count_by_kind: dict[str, int]
    opening: Money
    closing: Money

    @property
    def net(self) -> Money:
        """The movement over the window, signed the way the held balance moves."""
        return Money(sum(self.by_kind[kind].cents * SIGN_BY_KIND[kind] for kind in KIND_ORDER))

    @property
    def count(self) -> int:
        return sum(self.count_by_kind.values())

    def reconciles(self) -> bool:
        """Whether opening plus the signed movement is the closing balance."""
        return self.opening + self.net == self.closing


def _totals(
    connection: sqlite3.Connection, start: date, end: date
) -> tuple[dict[str, Money], dict[str, int]]:
    rows = connection.execute(
        """
        SELECT kind, sum(amount_cents) AS amount, count(*) AS moves
          FROM deposits
         WHERE moved_on BETWEEN ? AND ?
         GROUP BY kind
        """,
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    amounts = {kind: Money.zero() for kind in KIND_ORDER}
    counts = dict.fromkeys(KIND_ORDER, 0)
    for row in rows:
        kind = str(row["kind"])
        if kind not in amounts:
            continue
        amounts[kind] = Money(integer(row, "amount"))
        counts[kind] = integer(row, "moves")
    return amounts, counts


def _held_before(connection: sqlite3.Connection, day: date) -> Money:
    """What the marina held at the start of a day, across every contract."""
    row = connection.execute(
        "SELECT coalesce(sum(CASE kind"
        " WHEN 'received' THEN amount_cents"
        " WHEN 'restored' THEN amount_cents"
        " ELSE -amount_cents END), 0) AS held"
        " FROM deposits WHERE moved_on < ?",
        (day.isoformat(),),
    ).fetchone()
    return Money(0 if row is None else integer(row, "held"))


def build_deposit_flow(connection: sqlite3.Connection, period: DateRange) -> DepositFlow:
    """Read the deposit movements of a window and reconcile the held balance across it."""
    amounts, counts = _totals(connection, period.start, period.end)
    opening = _held_before(connection, period.start)
    closing = _held_before(connection, date.fromordinal(period.end.toordinal() + 1))
    return DepositFlow(
        period=period,
        by_kind=amounts,
        count_by_kind=counts,
        opening=opening,
        closing=closing,
    )


@dataclass(frozen=True, slots=True)
class OwnerDepositFlow:
    """One owner's deposit movements over a window, and where they left the holding."""

    owner_name: str
    by_kind: dict[str, Money]
    net: Money

    @property
    def moved(self) -> Money:
        """Everything that moved, whichever way, for a quick sense of the activity."""
        return Money.sum(self.by_kind.values())


def deposit_flow_by_owner(
    connection: sqlite3.Connection, period: DateRange
) -> tuple[OwnerDepositFlow, ...]:
    """The window's deposit movements split by owner, largest net movement first.

    The office answers "whose deposit is this" at the counter, and the answer has to come from
    the movements rather than from the contract total, which says what was agreed rather than
    what happened.
    """
    rows = connection.execute(
        """
        SELECT o.name AS owner_name, d.kind AS kind, sum(d.amount_cents) AS amount
          FROM deposits d
          JOIN contracts c ON c.id = d.contract_id
          JOIN owners o ON o.id = c.owner_id
         WHERE d.moved_on BETWEEN ? AND ?
         GROUP BY owner_name, kind
        """,
        (period.start.isoformat(), period.end.isoformat()),
    ).fetchall()
    collected: dict[str, dict[str, Money]] = {}
    for row in rows:
        name = text(row, "owner_name")
        collected.setdefault(name, {})[text(row, "kind")] = Money(integer(row, "amount"))
    found = [
        OwnerDepositFlow(
            owner_name=name,
            by_kind=methods,
            net=Money(sum(amount.cents * SIGN_BY_KIND[kind] for kind, amount in methods.items())),
        )
        for name, methods in collected.items()
    ]
    found.sort(key=lambda row: (-abs(row.net.cents), row.owner_name))
    return tuple(found)


def deposit_flow_series(
    connection: sqlite3.Connection, *, months: int, ending: DateRange
) -> list[tuple[str, DepositFlow]]:
    """The deposit movements repeated backwards from a month, oldest first.

    A month says what moved; the series says whether the marina is holding more of other people's
    money than it did, which is the number that has to be given back at the end of a season.
    """
    wanted = month_windows(months, ending=ending)
    return [
        (period.start.strftime("%Y-%m"), build_deposit_flow(connection, period))
        for period in wanted
    ]
