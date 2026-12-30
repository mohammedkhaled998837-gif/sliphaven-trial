"""A month-by-month summary of the marina's money, on one row per month.

Every other report answers one question about one month. This one is the sheet an owner reads
before a year-end conversation: what was billed, what came in, what is still owed, what is held
for other people and what was in the bank. Each column comes from the report that owns it, so the
summary cannot disagree with the detail behind it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.cash import cash_position
from sliphaven.domain.reports.collections import build_collections
from sliphaven.domain.reports.deposit_flow import build_deposit_flow
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds


@dataclass(frozen=True, slots=True)
class MonthSummary:
    """One month of the marina's money, as the year-end sheet reads it."""

    month: str
    billed: Money
    collected: Money
    still_owed: Money
    cash: Money
    receivable: Money
    deposits_held: Money
    revenue: Money


def monthly_summary(
    connection: sqlite3.Connection, clock: Clock, *, months: int, ending: DateRange
) -> list[MonthSummary]:
    """The summary repeated backwards from a month, oldest first.

    Billing and collection are read for the month's own period; cash, receivables and deposits are
    read from the ledger as of that month's last day, so a later entry cannot change a closed month.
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
    rows: list[MonthSummary] = []
    for period in wanted:
        billed = build_collections(connection, period)
        deposits = build_deposit_flow(connection, period)
        last_day = date.fromordinal(period.end.toordinal() - 1)
        position = cash_position(connection, clock, as_of=last_day)
        rows.append(
            MonthSummary(
                month=period.start.strftime("%Y-%m"),
                billed=billed.billed,
                collected=billed.collected,
                still_owed=billed.still_owed,
                cash=position.cash,
                receivable=position.receivable,
                deposits_held=deposits.closing,
                revenue=position.revenue,
            )
        )
    return rows
