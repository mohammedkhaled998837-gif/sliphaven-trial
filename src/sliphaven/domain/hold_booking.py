"""Turning a held berth into a booking, without retyping the dates.

The office holds a berth for a survey on Thursday, the survey goes well, and the boat wants the
berth from the day it was held. Keying the booking in from scratch is where the dates get typed one
day out and the hold is left standing over a berth that is now sold, so the two people who call on
Friday are told different things.

So the hold becomes the booking: same berth, same days, the hold released in the same transaction.
The berth is checked against everything else on the yard first, the hold itself excepted, because a
hold that has been double-sold is exactly what this is meant to stop.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with, with_notes
from sliphaven.errors import RuleViolation
from sliphaven.spec.entities import BerthHold, Stay
from sliphaven.store.connection import transaction
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.berth_holds import BerthHoldRepository
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository
from sliphaven.store.repositories.stays import StayRepository


@dataclass(frozen=True, slots=True)
class HeldBooking:
    """The booking a hold became, and the hold it was."""

    hold: BerthHold
    stay: Stay
    berth_code: str

    @property
    def nights(self) -> int:
        return self.stay.period.nights


def book_held_berth(
    connection: sqlite3.Connection,
    clock: Clock,
    hold_id: str,
    *,
    vessel_ref: str,
    plan_ref: str,
    liveaboard: bool,
    actor: str,
) -> HeldBooking:
    """Book the days a hold was keeping, and let the hold go in the same breath."""
    holds = BerthHoldRepository(connection, clock)
    hold = holds.get(hold_id)
    if not hold.is_live:
        raise RuleViolation(
            "that hold was already let go",
            hold=hold_id,
            on=None if hold.released_on is None else hold.released_on.isoformat(),
        )
    today = clock.today()
    if hold.period.end <= today:
        raise RuleViolation(
            "that hold has run out",
            hold=hold_id,
            until=hold.period.end.isoformat(),
            today=today.isoformat(),
        )
    vessel = resolve.vessel(connection, clock, vessel_ref)
    plan = resolve.rate_plan(connection, clock, plan_ref)
    berth = BerthRepository(connection, clock).get(hold.berth_id)
    windows = [
        window
        for window in OccupancyRepository(connection, clock).windows(hold.period)
        if not (window.kind == "hold" and window.ref_id == hold.id)
    ]
    taken = conflicts_with(berth, hold.period, windows)
    if taken:
        raise RuleViolation(
            with_notes("the berth was taken by somebody else while it was held", taken),
            berth=berth.code,
            from_date=hold.period.start.isoformat(),
            to_date=hold.period.end.isoformat(),
            what=taken[0].kind,
        )
    with transaction(connection):
        stay = StayRepository(connection, clock).create(
            owner_id=vessel.owner_id,
            vessel_id=vessel.id,
            berth_id=berth.id,
            period=hold.period,
            rate_plan_id=plan.id,
            liveaboard=liveaboard,
            actor=actor,
        )
        released = holds.release(hold_id, on=today, actor=actor)
    return HeldBooking(hold=released, stay=stay, berth_code=berth.code)
