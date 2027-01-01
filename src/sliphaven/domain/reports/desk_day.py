"""One day at the desk, in the order the office counts it.

The morning asks what happened yesterday: what came in, what was billed, what was given back and
what was given up on. Each figure is read from the report that owns it, so the day sheet cannot
disagree with the month it belongs to.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.reports.deposits import deposits_held
from sliphaven.domain.reports.disputes import build_dispute_report
from sliphaven.domain.reports.takings import build_takings
from sliphaven.money import Money
from sliphaven.periods import DateRange


@dataclass(frozen=True, slots=True)
class DeskDay:
    """One day's money, as the office reads it before the day starts."""

    day: date
    taken: dict[str, Money] = field(default_factory=dict)
    payments: int = 0
    billed: Money = field(default_factory=Money.zero)
    voided: Money = field(default_factory=Money.zero)
    credited: Money = field(default_factory=Money.zero)
    reversed_payments: Money = field(default_factory=Money.zero)
    deposits_moved: Money = field(default_factory=Money.zero)
    given_back: Money = field(default_factory=Money.zero)
    given_up: Money = field(default_factory=Money.zero)
    disputes_raised: int = 0
    deposits_still_held: Money = field(default_factory=Money.zero)

    @property
    def total_taken(self) -> Money:
        return Money.sum(self.taken.values())

    @property
    def quiet(self) -> bool:
        """Whether nothing at all happened, which is a fact worth stating plainly."""
        return (
            self.payments == 0
            and self.billed.is_zero
            and self.voided.is_zero
            and self.credited.is_zero
            and self.reversed_payments.is_zero
            and self.deposits_moved.is_zero
            and self.given_back.is_zero
            and self.given_up.is_zero
            and self.disputes_raised == 0
        )


def build_desk_day(connection: sqlite3.Connection, clock: Clock, *, day: date) -> DeskDay:
    """Read one day's takings, deposit movements, refunds, write-offs and queries.

    A refund or a write-off dated on the day is counted on the day, not on the day the invoice was
    raised: the office is closing a drawer, not re-reading a bill.
    """
    window = DateRange(day, date.fromordinal(day.toordinal() + 1))
    takings = build_takings(connection, window)
    from sliphaven.store.money_days import movements

    totals = movements(
        connection,
        """
        SELECT coalesce(sum(amount_cents) FILTER (WHERE event<>'void'),0) billed,
               coalesce(-sum(amount_cents) FILTER (WHERE event='void'),0) voided,
               coalesce(sum(credited),0) credited,
               coalesce(-sum(paid) FILTER (WHERE event='refund'),0) refunded,
               coalesce(sum(written),0) written,
               (SELECT coalesce(sum(amount_cents),0) FROM deposit_moves) deposited
        FROM movements
    """,
        window,
    )[0]
    disputes = build_dispute_report(connection, window)
    return DeskDay(
        day=day,
        taken=dict(takings.by_method()),
        payments=takings.count,
        deposits_moved=Money(totals["deposited"]),
        given_back=Money(totals["refunded"]),
        given_up=Money(totals["written"]),
        billed=Money(totals["billed"]),
        credited=Money(totals["credited"]),
        voided=Money(totals["voided"]),
        reversed_payments=takings.reversed_total,
        disputes_raised=sum(1 for row in disputes.rows if row.raised_on == day),
        deposits_still_held=Money.sum(entry.held for entry in deposits_held(connection, on=day)),
    )
