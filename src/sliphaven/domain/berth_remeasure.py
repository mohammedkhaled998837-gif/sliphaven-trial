"""A berth that was surveyed, rebuilt or reclassified.

Docks do not stay the size they were drawn at: a pontoon is rebuilt longer, a berth that took a
thirty-footer is reclassified after a survey, a silting season takes half a metre off the depth. The
measurements change and the price the berth carries changes with them.

What is refused is a measurement that would leave a boat already on the berth outside it. The
contract was signed against a berth the vessel fitted, so shrinking one under a boat is a
conversation with the owner, not an edit.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain.fit import FitPolicy, evaluate_fit
from sliphaven.errors import RuleViolation
from sliphaven.spec.entities import Berth
from sliphaven.spec.enums import BerthClass
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.vessels import VesselRepository


@dataclass(frozen=True, slots=True)
class Remeasured:
    """The berth as it now stands, and the measurements it carried before."""

    berth: Berth
    was_length_mm: int
    was_beam_mm: int
    was_depth_mm: int
    was_class: BerthClass

    @property
    def shrank(self) -> bool:
        """True when the berth is smaller than it was, which is the case that matters."""
        return (
            self.berth.length_mm < self.was_length_mm
            or self.berth.beam_mm < self.was_beam_mm
            or self.berth.depth_mm < self.was_depth_mm
        )


def _boats_on(connection: sqlite3.Connection, berth_id: str) -> list[str]:
    """The vessels whose agreement is running on this berth right now."""
    rows = connection.execute(
        "SELECT vessel_id FROM contracts WHERE berth_id = ? AND status = 'active'"
        " UNION SELECT vessel_id FROM stays WHERE berth_id = ? AND checked_out_on IS NULL",
        (berth_id, berth_id),
    ).fetchall()
    return [str(row[0]) for row in rows]


def remeasure_berth(
    connection: sqlite3.Connection,
    clock: Clock,
    berth_id: str,
    *,
    policy: FitPolicy,
    berth_class: BerthClass | None = None,
    length_mm: int | None = None,
    beam_mm: int | None = None,
    depth_mm: int | None = None,
    on: date | None = None,
    actor: str,
) -> Remeasured:
    """Write a berth's real measurements, refusing one that leaves a boat on it outside."""
    with transaction(connection):
        berths = BerthRepository(connection, clock)
        before = berths.get(berth_id)
        after = berths.remeasure(
            before.id,
            berth_class=berth_class,
            length_mm=length_mm,
            beam_mm=beam_mm,
            depth_mm=depth_mm,
            actor=actor,
        )
        if after != before:
            vessels = VesselRepository(connection, clock)
            for vessel_id in _boats_on(connection, after.id):
                result = evaluate_fit(vessels.get(vessel_id), after, policy)
                if not result.fits:
                    raise RuleViolation(
                        "a boat on that berth would no longer fit it",
                        berth=after.code,
                        vessel=vessel_id,
                        findings=[finding.code for finding in result.findings],
                    )
    return Remeasured(
        berth=after,
        was_length_mm=before.length_mm,
        was_beam_mm=before.beam_mm,
        was_depth_mm=before.depth_mm,
        was_class=before.berth_class,
    )
