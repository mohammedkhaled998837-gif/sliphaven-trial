"""Berths promised to somebody who has not signed, and what the promise is worth.

A hold is a favour that costs money: the berth cannot be let while it is held, so every day on the
hold is a day the marina could have earned on it. The office promises holds all season without a
figure attached. This report puts one on each, at the class's own monthly tariff, so the promise is
made knowing what it is worth.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sliphaven.money import Money
from sliphaven.spec.enums import RateUnit
from sliphaven.store.repositories.common import opt_text, text

#: The days a month is worth when a monthly tariff is turned into a daily one.
DAYS_IN_RATE_MONTH = 30


@dataclass(frozen=True, slots=True)
class HeldBerth:
    """One held berth, who it is held for, and what the days on it would have earned."""

    hold_id: str
    berth_id: str
    berth_code: str
    berth_class: str
    holder: str
    contact: str | None
    from_date: date
    until: date
    days: int
    days_left: int
    daily_rate: Money

    @property
    def worth(self) -> Money:
        """What the berth would have earned at its class tariff over the days it is held."""
        return Money(self.daily_rate.cents * self.days)

    @property
    def expiring(self) -> bool:
        """Whether the hold runs out inside the week, which is when somebody has to ring."""
        return 0 < self.days_left <= 7


@dataclass(frozen=True, slots=True)
class HoldsReport:
    on: date
    rows: tuple[HeldBerth, ...]

    @property
    def count(self) -> int:
        return len(self.rows)

    @property
    def worth(self) -> Money:
        return Money.sum(row.worth for row in self.rows)

    @property
    def expiring(self) -> tuple[HeldBerth, ...]:
        return tuple(row for row in self.rows if row.expiring)

    def by_dock(self) -> dict[str, int]:
        """How many berths each dock is holding for somebody."""
        totals: dict[str, int] = {}
        for row in self.rows:
            totals[row.berth_code[:1]] = totals.get(row.berth_code[:1], 0) + 1
        return dict(sorted(totals.items()))


def _daily_rate(amount: Money, unit: RateUnit) -> Money:
    """A tariff turned into what one day on the berth is worth."""
    if unit is RateUnit.NIGHT:
        return amount
    return Money(round(Decimal(amount.cents) / Decimal(DAYS_IN_RATE_MONTH)))


def _rates(connection: sqlite3.Connection) -> dict[str, tuple[Money, RateUnit]]:
    """The newest tariff per berth class, and what unit it is priced in."""
    rows = connection.execute(
        """
        SELECT berth_class, amount_cents, unit, effective_from
          FROM rate_plans
         ORDER BY berth_class, effective_from
        """
    ).fetchall()
    rates: dict[str, tuple[Money, RateUnit]] = {}
    for row in rows:
        rates[text(row, "berth_class")] = (
            Money(int(row["amount_cents"])),
            RateUnit.parse(text(row, "unit")),
        )
    return rates


def build_holds_report(connection: sqlite3.Connection, *, on: date) -> HoldsReport:
    """Every hold still standing on a day, with what its days would have earned."""
    rows = connection.execute(
        """
        SELECT h.id AS hold_id, h.berth_id AS berth_id, b.code AS berth_code,
               b.berth_class AS berth_class, h.holder AS holder, h.contact AS contact,
               h.held_from AS held_from, h.held_until AS held_until
          FROM berth_holds h
          JOIN berths b ON b.id = h.berth_id
         WHERE h.released_on IS NULL AND h.held_until > ?
         ORDER BY h.held_until, b.code
        """,
        (on.isoformat(),),
    ).fetchall()
    rates = _rates(connection)
    found = []
    for row in rows:
        until = date.fromisoformat(text(row, "held_until"))
        start = date.fromisoformat(text(row, "held_from"))
        amount, unit = rates.get(text(row, "berth_class"), (Money.zero(), RateUnit.NIGHT))
        found.append(
            HeldBerth(
                hold_id=text(row, "hold_id"),
                berth_id=text(row, "berth_id"),
                berth_code=text(row, "berth_code"),
                berth_class=text(row, "berth_class"),
                holder=text(row, "holder"),
                contact=opt_text(row, "contact"),
                from_date=start,
                until=until,
                days=max((until - start).days, 0),
                days_left=max((until - on).days, 0),
                daily_rate=_daily_rate(amount, unit),
            )
        )
    return HoldsReport(on=on, rows=tuple(found))


#: How long after a hold ends a booking on the same berth still counts as the hold's own.
CONVERSION_WINDOW_DAYS = 7


@dataclass(frozen=True, slots=True)
class HoldOutcome:
    """One hold that has ended, and what became of the berth it was keeping."""

    hold_id: str
    berth_code: str
    holder: str
    ended_on: date
    released: bool
    booked_on: date | None

    @property
    def booked(self) -> bool:
        """True when a booking started on that berth inside the window after the hold ended."""
        return self.booked_on is not None


@dataclass(frozen=True, slots=True)
class OutcomeReport:
    """What happened to the holds that ended in a window."""

    start: date
    end: date
    rows: tuple[HoldOutcome, ...]

    @property
    def ended(self) -> int:
        return len(self.rows)

    @property
    def booked(self) -> int:
        return sum(1 for row in self.rows if row.booked)

    @property
    def let_go(self) -> int:
        """The holds the office released before their day, which is a prospect who answered."""
        return sum(1 for row in self.rows if row.released)

    @property
    def rate(self) -> float:
        """The share of ended holds that turned into a booking, as a percentage."""
        return round(100 * self.booked / self.ended, 1) if self.ended else 0.0


def build_outcome_report(
    connection: sqlite3.Connection,
    *,
    start: date,
    end: date,
) -> OutcomeReport:
    """What became of the holds that ended in a window.

    A hold is only worth the afternoon it costs if the prospect turns up, and the yard has no way of
    knowing which promises it keeps without counting them. A booking is a stay or a contract that
    started on the same berth inside the week after the hold ended, which is the shape a converted
    hold actually takes: the survey on Thursday, the boat in on Saturday.
    """
    rows = connection.execute(
        """
        SELECT h.id AS hold_id, b.code AS berth_code, h.holder AS holder,
               h.held_from AS held_from, h.held_until AS held_until,
               h.released_on AS released_on
          FROM berth_holds h
          JOIN berths b ON b.id = h.berth_id
         WHERE (h.released_on >= ? AND h.released_on < ?)
            OR (h.released_on IS NULL AND h.held_until >= ? AND h.held_until < ?)
         ORDER BY h.held_until, b.code
        """,
        (start.isoformat(), end.isoformat(), start.isoformat(), end.isoformat()),
    ).fetchall()
    outcomes: list[HoldOutcome] = []
    for row in rows:
        berth_code = text(row, "berth_code")
        until = date.fromisoformat(text(row, "held_until"))
        released = opt_text(row, "released_on") is not None
        ended_on = date.fromisoformat(opt_text(row, "released_on") or text(row, "held_until"))
        outcomes.append(
            HoldOutcome(
                hold_id=text(row, "hold_id"),
                berth_code=berth_code,
                holder=text(row, "holder"),
                ended_on=ended_on,
                released=released,
                booked_on=_booking_after(connection, text(row, "hold_id"), until),
            )
        )
    return OutcomeReport(start=start, end=end, rows=tuple(outcomes))


def _booking_after(connection: sqlite3.Connection, hold_id: str, until: date) -> date | None:
    """The first booking on the held berth inside the window after the hold ended."""
    horizon = date.fromordinal(until.toordinal() + CONVERSION_WINDOW_DAYS)
    row = connection.execute(
        """
        SELECT MIN(started) AS started FROM (
            SELECT s.arrival_date AS started
              FROM stays s
              JOIN berth_holds h ON h.berth_id = s.berth_id
             WHERE h.id = ? AND s.arrival_date >= h.held_from AND s.arrival_date <= ?
            UNION ALL
            SELECT c.start_date
              FROM contracts c
              JOIN berth_holds h ON h.berth_id = c.berth_id
             WHERE h.id = ? AND c.start_date >= h.held_from AND c.start_date <= ?
        )
        """,
        (hold_id, horizon.isoformat(), hold_id, horizon.isoformat()),
    ).fetchone()
    started = None if row is None else row["started"]
    return None if started is None else date.fromisoformat(started)
