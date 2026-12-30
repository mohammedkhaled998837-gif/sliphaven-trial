"""Offering a berth that has just come free to the right waiting entry.

The order is the marina's own policy written down: highest priority first, then
the longest wait. A candidate is skipped only for a reason the office can see —
the boat does not fit, or the entry does not want a berth that short.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from sliphaven.clock import Clock
from sliphaven.domain.availability import conflicts_with
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Berth, Vessel, WaitlistEntry
from sliphaven.spec.enums import WaitlistStatus
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository, OccupancyWindow
from sliphaven.store.repositories.vessels import VesselRepository
from sliphaven.store.repositories.waitlist import WaitlistRepository


@dataclass(frozen=True, slots=True)
class Candidate:
    entry: WaitlistEntry
    vessel_name: str
    eligible: bool
    reason: str


@dataclass(frozen=True, slots=True)
class Promotion:
    berth: Berth
    period: DateRange
    candidates: tuple[Candidate, ...]
    offered: WaitlistEntry | None

    @property
    def is_offered(self) -> bool:
        return self.offered is not None


def promote(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    berth_id: str,
    period: DateRange,
    policy: FitPolicy,
    actor: str,
    tide_mm: int = 0,
    offer: bool = True,
) -> Promotion:
    """Rank the waiting list against one berth and offer it to the best fit."""
    if period.days < 1:
        raise ValidationError("a promotion needs a window of at least one day")
    with transaction(connection):
        berth = BerthRepository(connection, clock).get(berth_id)
        windows = OccupancyRepository(connection, clock).windows(period)
        blocked = conflicts_with(berth, period, windows)
        entries = WaitlistRepository(connection, clock).list_waiting(berth.berth_class)
        vessels = {
            vessel.id: vessel
            for vessel in VesselRepository(connection, clock).list_by_ids(
                sorted({entry.vessel_id for entry in entries})
            )
        }
        candidates = [
            _judge(entry, vessels.get(entry.vessel_id), berth, policy, tide_mm, blocked)
            for entry in entries
        ]
        chosen = next((candidate for candidate in candidates if candidate.eligible), None)
        if chosen is None or not offer:
            return Promotion(berth=berth, period=period, candidates=tuple(candidates), offered=None)
        offered = WaitlistRepository(connection, clock).set_status(
            chosen.entry.id, WaitlistStatus.OFFERED, actor=actor
        )
    return Promotion(berth=berth, period=period, candidates=tuple(candidates), offered=offered)


def _judge(
    entry: WaitlistEntry,
    vessel: Vessel | None,
    berth: Berth,
    policy: FitPolicy,
    tide_mm: int,
    blocked: tuple[OccupancyWindow, ...],
) -> Candidate:
    if vessel is None:
        return Candidate(entry, "unknown", False, "the vessel on the entry is gone")
    if blocked:
        return Candidate(entry, vessel.name, False, "the berth is not free for that window")
    if berth.length_mm < entry.min_length_mm:
        return Candidate(
            entry,
            vessel.name,
            False,
            f"the berth is shorter than the {entry.min_length_mm} mm the entry asks for",
        )
    fit = evaluate_fit(vessel, berth, policy, tide_mm=tide_mm)
    if not fit.fits:
        return Candidate(
            entry,
            vessel.name,
            False,
            "the vessel does not fit: " + ", ".join(f.code for f in fit.findings),
        )
    return Candidate(entry, vessel.name, True, "eligible")
