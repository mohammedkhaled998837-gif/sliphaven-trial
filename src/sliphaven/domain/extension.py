"""Keeping a transient boat a few more nights.

An extension is not a new booking: the boat stays where it is, the plan stays
what it was, and the only thing that moves is the departure date. What the
office needs before it says yes is whether the berth is still free for the extra
nights and what those nights cost, so both are answered before anything is
written.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with, with_notes
from sliphaven.domain.pricing.stays import extension_nights, quote_extension
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.charges import ChargeLine
from sliphaven.spec.entities import Stay
from sliphaven.spec.enums import StayStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository
from sliphaven.store.repositories.rate_plans import RatePlanRepository
from sliphaven.store.repositories.stays import StayRepository


@dataclass(frozen=True, slots=True)
class StayExtension:
    """The stay as it stands after the extension, and what the extra nights cost."""

    stay: Stay
    extension: DateRange
    nights: int
    lines: tuple[ChargeLine, ...]

    @property
    def total(self) -> Money:
        if not self.lines:
            return Money.zero()
        return sum((line.amount for line in self.lines), start=self.lines[0].amount.zero())


def extend_stay(
    connection: sqlite3.Connection,
    clock: Clock,
    stay_id: str,
    new_departure: date,
    *,
    actor: str,
    dry_run: bool = False,
) -> StayExtension:
    """Move a stay's departure later, refusing if the berth is taken meanwhile."""
    with transaction(connection):
        stays = StayRepository(connection, clock)
        stay = stays.get(stay_id)
        if stay.status is StayStatus.CHECKED_OUT:
            raise RuleViolation("a stay that has left cannot be extended", stay=stay_id)
        if stay.status is StayStatus.CANCELLED:
            raise RuleViolation("a cancelled stay cannot be extended", stay=stay_id)
        if stay.berth_id is None:
            raise ValidationError("a stay with no berth cannot be extended", stay=stay_id)
        if new_departure <= stay.period.end:
            raise ValidationError(
                "an extension has to move the departure later",
                current=stay.period.end.isoformat(),
                given=new_departure.isoformat(),
            )
        extension = DateRange(stay.period.end, new_departure)
        berth = BerthRepository(connection, clock).get(stay.berth_id)
        plan = RatePlanRepository(connection, clock).get(stay.rate_plan_id)
        nights = extension_nights(plan, stay, new_departure)
        windows = [
            window
            for window in OccupancyRepository(connection, clock).windows(extension)
            if not (window.kind == "stay" and window.ref_id == stay.id)
        ]
        conflicts = conflicts_with(berth, extension, windows)
        if conflicts:
            raise RuleViolation(
                with_notes("the berth is taken for part of the extra nights", conflicts),
                berth=berth.code,
                from_date=extension.start.isoformat(),
                to_date=extension.end.isoformat(),
            )
        lines = tuple(quote_extension(plan, berth, stay, new_departure))
        if dry_run:
            return StayExtension(stay=stay, extension=extension, nights=nights, lines=lines)
        updated = stays.set_departure(stay_id, new_departure, actor=actor)
    return StayExtension(stay=updated, extension=extension, nights=nights, lines=lines)
