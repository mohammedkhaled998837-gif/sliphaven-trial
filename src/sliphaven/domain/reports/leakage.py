"""What the marina gave away this month, and what share of the bill it was.

A waiver here, a credit note there, a write-off at the end of the season: each of them is a
decision somebody made for a reason, and each has its own report. Nobody adds them up. This does:
the four ways money leaves a bill without being paid, the total, and what share of the month's
billing that is. A marina giving away a tenth of its revenue needs to know it before the review.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.money_days import movements

#: The four ways a bill is reduced without anybody paying it.
KINDS = ("fee waivers", "credit notes", "write-offs", "reversed payments")


@dataclass(frozen=True, slots=True)
class Leakage:
    """What one month gave away, by kind, against what it billed."""

    period: DateRange
    given: dict[str, Money]
    billed: Money

    @property
    def total(self) -> Money:
        return Money.sum(self.given.get(kind, Money.zero()) for kind in KINDS)

    @property
    def net(self) -> Money:
        """What the month billed with the money given away taken off it."""
        return self.billed - self.total

    @property
    def share(self) -> Decimal:
        """How much of the billing the giveaways come to, as a fraction of one."""
        if self.billed.is_zero:
            return Decimal(0)
        return (Decimal(self.total.cents) / Decimal(self.billed.cents)).quantize(Decimal("0.001"))

    @property
    def worst(self) -> str | None:
        """The kind that took the most off the month, or nothing when the month gave nothing."""
        taken = {kind: amount for kind, amount in self.given.items() if not amount.is_zero}
        if not taken:
            return None
        return max(taken, key=lambda kind: taken[kind].cents)


def build_leakage(connection: sqlite3.Connection, *, period: DateRange) -> Leakage:
    """Count fee credits once, under waivers, even if a general credit includes fees."""
    row = movements(
        connection,
        """
        SELECT coalesce(sum(m.amount_cents),0) billed,
               coalesce(sum(m.written),0) losses,
               coalesce(-sum(m.paid) FILTER (WHERE m.event='reversal'),0) reversed,
               coalesce(sum(m.credited) FILTER (WHERE n.revenue_kind IS NOT 'late_fee'),0) notes,
               (SELECT coalesce(sum(amount_cents),0) FROM dated_waivers) waived
        FROM movements m LEFT JOIN credit_notes n ON m.event='credit' AND n.id=m.id
        """,
        period,
    )[0]
    given = {
        "fee waivers": Money(row["waived"]),
        "credit notes": Money(row["notes"]),
        "write-offs": Money(row["losses"]),
        "reversed payments": Money(row["reversed"]),
    }
    return Leakage(period=period, given=given, billed=Money(row["billed"]))


def months_with_leakage(
    connection: sqlite3.Connection, *, since: date, until: date
) -> list[tuple[str, Money]]:
    """Every month in the window that gave something away, oldest first."""
    rows = movements(
        connection,
        """
        SELECT substr(day,1,7) month,sum(cents) cents FROM (
            SELECT waived_on day,amount_cents cents FROM dated_waivers
            UNION ALL
            SELECT m.day,m.credited FROM movements m JOIN credit_notes n ON n.id=m.id
             WHERE m.event='credit' AND n.revenue_kind IS NOT 'late_fee'
            UNION ALL
            SELECT day,written FROM movements WHERE written<>0
            UNION ALL
            SELECT day,-paid FROM movements WHERE event='reversal'
        ) GROUP BY month ORDER BY month
        """,
        DateRange(since, until),
    )
    return [(str(row["month"]), Money(int(row["cents"]))) for row in rows]
