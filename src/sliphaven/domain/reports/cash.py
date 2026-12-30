"""What moved through the bank in a period, and where it started.

The ledger knows every posting, so the cash position is a matter of adding up
the cash account: what it held before the period, what came in, what went out,
and what it holds at the end. The deposits the marina holds for owners are shown
beside it, because that money sits in the same bank account without belonging to
the marina.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.common import integer


@dataclass(frozen=True, slots=True)
class CashReport:
    period: DateRange
    opening: Money
    taken: Money
    spent: Money
    held_for_owners: Money
    receivable: Money

    @property
    def movement(self) -> Money:
        return self.taken - self.spent

    @property
    def closing(self) -> Money:
        return self.opening + self.movement

    @property
    def own_money(self) -> Money:
        """What is left once the owners' deposits are set aside."""
        return self.closing - self.held_for_owners


def _sum(connection: sqlite3.Connection, sql: str, params: tuple[object, ...]) -> int:
    row = connection.execute(sql, params).fetchone()
    return integer(row, "total") if row is not None else 0


def build_cash_report(connection: sqlite3.Connection, period: DateRange) -> CashReport:
    """Cash in, cash out and the closing position for one period."""
    start = period.start.isoformat()
    end = period.end.isoformat()
    opening = _sum(
        connection,
        "SELECT coalesce(sum(debit_cents - credit_cents), 0) AS total FROM ledger_entries "
        "WHERE account = ? AND created_at < ?",
        (Account.CASH.value, start),
    )
    taken = _sum(
        connection,
        "SELECT coalesce(sum(debit_cents), 0) AS total FROM ledger_entries "
        "WHERE account = ? AND created_at >= ? AND created_at < ?",
        (Account.CASH.value, start, end),
    )
    spent = _sum(
        connection,
        "SELECT coalesce(sum(credit_cents), 0) AS total FROM ledger_entries "
        "WHERE account = ? AND created_at >= ? AND created_at < ?",
        (Account.CASH.value, start, end),
    )
    held = _sum(
        connection,
        "SELECT coalesce(sum(credit_cents - debit_cents), 0) AS total FROM ledger_entries "
        "WHERE account = ? AND created_at < ?",
        (Account.CUSTOMER_DEPOSITS.value, end),
    )
    receivable = _sum(
        connection,
        "SELECT coalesce(sum(debit_cents - credit_cents), 0) AS total FROM ledger_entries "
        "WHERE account = ? AND created_at < ?",
        (Account.RECEIVABLE.value, end),
    )
    return CashReport(
        period=period,
        opening=Money(opening),
        taken=Money(taken),
        spent=Money(spent),
        held_for_owners=Money(held),
        receivable=Money(receivable),
    )


@dataclass(frozen=True, slots=True)
class CashPosition:
    """Where the marina stands: what it holds, what it is owed, what it owes back."""

    balances: dict[str, int]

    def balance(self, account: str) -> Money:
        """The account as the ledger carries it: debit minus credit, in cents."""
        return Money(self.balances.get(account, 0))

    @property
    def cash(self) -> Money:
        return self.balance("cash")

    @property
    def receivable(self) -> Money:
        return self.balance("receivable")

    @property
    def deposits_held(self) -> Money:
        """The liability, shown as a positive number of somebody else's money."""
        held = self.balance("customer_deposits")
        return Money(-held.cents) if held.cents < 0 else held

    @property
    def revenue(self) -> Money:
        """Everything earned so far, as a positive number."""
        earned = [
            -amount
            for account, amount in self.balances.items()
            if account.endswith("_revenue") or account == "bad_debt"
        ]
        return Money(sum(earned))

    @property
    def reconciles(self) -> bool:
        """Whether the position adds up to nothing, which is what a double entry means."""
        return sum(self.balances.values()) == 0


def cash_position(
    connection: sqlite3.Connection, clock: Clock, *, as_of: date | None = None
) -> CashPosition:
    """The ledger read as a position: cash, receivables, deposits held and revenue earned.

    The trial balance is a bookkeeping document; this is the same figures said the way an owner
    asks the question at the end of a season: what is in the bank, what is still owed to us, what
    are we holding for other people, and what did we earn.
    """
    from sliphaven.store.repositories.ledger import LedgerRepository

    return CashPosition(balances=LedgerRepository(connection, clock).trial_balance(as_of=as_of))


def position_series(
    connection: sqlite3.Connection, clock: Clock, *, months: int, ending: DateRange
) -> list[tuple[str, CashPosition]]:
    """The position at the end of each month in a window, oldest first.

    A single position says where the marina stands; the series says whether it is getting better.
    Each point is read as of the last day of its month, from the same ledger, so the months are
    comparable rather than each being counted a different way.
    """
    from sliphaven.periods import month_bounds

    if months < 1:
        raise ValidationError("a series needs at least one month", given=months)
    year, month = ending.start.year, ending.start.month
    wanted: list[tuple[str, date]] = []
    for _ in range(months):
        bounds = month_bounds(year, month)
        wanted.append(
            (bounds.start.strftime("%Y-%m"), date.fromordinal(bounds.end.toordinal() - 1))
        )
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    wanted.reverse()
    return [(label, cash_position(connection, clock, as_of=day)) for label, day in wanted]
