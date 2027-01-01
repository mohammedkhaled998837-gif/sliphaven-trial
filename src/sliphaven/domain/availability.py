"""Which berths can take a vessel over a window, and which conflict.

One pass over the occupancy windows answers the question for every berth, so a
marina with three hundred berths costs one query rather than three hundred.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.domain.fit import FitPolicy, FitResult, evaluate_fit
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth, Vessel
from sliphaven.store.repositories.occupancy import OccupancyWindow


@dataclass(frozen=True, slots=True)
class BerthAvailability:
    berth: Berth
    fit: FitResult
    conflicts: tuple[OccupancyWindow, ...]

    @property
    def available(self) -> bool:
        return self.fit.fits and not self.conflicts


@dataclass(frozen=True, slots=True)
class AvailabilityReport:
    period: DateRange
    vessel_id: str
    options: tuple[BerthAvailability, ...]

    @property
    def available(self) -> tuple[BerthAvailability, ...]:
        return tuple(option for option in self.options if option.available)

    @property
    def is_available(self) -> bool:
        return any(option.available for option in self.options)

    def ranked(self) -> tuple[BerthAvailability, ...]:
        """Available berths, tightest fit first, so the big berths stay free."""
        return tuple(
            sorted(
                self.available,
                key=lambda option: (
                    option.fit.spare_length_mm,
                    option.berth.length_mm,
                    option.berth.code,
                ),
            )
        )


def conflicts_with(
    berth: Berth, period: DateRange, windows: Iterable[OccupancyWindow]
) -> tuple[OccupancyWindow, ...]:
    """Windows that block ``berth`` during ``period``."""
    hits = []
    for window in windows:
        if not window.is_blocking or not window.period.overlaps(period):
            continue
        if window.berth_id == berth.id or (
            window.berth_id is None and window.dock_id == berth.dock_id
        ):
            hits.append(window)
    return tuple(hits)


def with_notes(message: str, conflicts: Iterable[OccupancyWindow]) -> str:
    """The refusal, followed by what the desk can do about each boat in the way."""
    return ". ".join([message, *(window.note for window in conflicts if window.note)])


def days_ahead(period: DateRange, today: date) -> DateRange:
    """The part of a booking a boat has still to use; one that has run out needs today."""
    if period.end <= today:
        return DateRange(today, today + timedelta(days=1))
    return DateRange(max(period.start, today), period.end)


def evaluate_availability(
    berths: Sequence[Berth],
    windows: Sequence[OccupancyWindow],
    vessel: Vessel,
    period: DateRange,
    policy: FitPolicy,
    *,
    tide_mm: int = 0,
) -> AvailabilityReport:
    if period.days < 1:
        raise ValidationError("an availability check needs a window of at least one day")
    options = tuple(
        BerthAvailability(
            berth=berth,
            fit=evaluate_fit(vessel, berth, policy, tide_mm=tide_mm),
            conflicts=conflicts_with(berth, period, windows),
        )
        for berth in berths
    )
    return AvailabilityReport(period=period, vessel_id=vessel.id, options=options)
