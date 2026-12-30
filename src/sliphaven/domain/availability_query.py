"""Which berths are free for a window, and which of those fit a boat.

This is the question the office is asked on the phone: "have you got something
for a twelve-metre boat in July?" It has to answer from the same rules the
booking does, or it promises a berth that check-in will refuse.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth, Vessel
from sliphaven.spec.enums import BerthClass, BerthStatus
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@dataclass(frozen=True, slots=True)
class FreeBerth:
    berth: Berth
    fits: bool | None
    reason: str


def free_berths(
    connection: sqlite3.Connection,
    clock: Clock,
    period: DateRange,
    policy: FitPolicy,
    *,
    berth_class: BerthClass | None = None,
    vessel: Vessel | None = None,
    tide_mm: int = 0,
) -> list[FreeBerth]:
    """Every in-service berth with nothing booked over ``period``.

    ``fits`` is ``None`` when no vessel was given: the caller only asked what is
    free, not what would suit a particular boat.
    """
    if period.days < 1:
        raise ValidationError("an availability query needs a window of at least one day")
    berths = [
        berth
        for berth in BerthRepository(connection, clock).list_all(berth_class=berth_class)
        if berth.status is BerthStatus.IN_SERVICE
    ]
    windows = OccupancyRepository(connection, clock).windows(period)
    free: list[FreeBerth] = []
    for berth in berths:
        if conflicts_with(berth, period, windows):
            continue
        if vessel is None:
            free.append(FreeBerth(berth=berth, fits=None, reason="free"))
            continue
        fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
        free.append(
            FreeBerth(
                berth=berth,
                fits=fit.fits,
                reason="fits" if fit.fits else ", ".join(f.code for f in fit.findings),
            )
        )
    return free
