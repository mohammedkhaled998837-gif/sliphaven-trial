"""A meter reading that was keyed wrong.

A reading is the only source of metered power, so a wrong figure is a wrong bill. The correction
does not delete the row: the reading keeps its day and its agreement, the new number replaces the
old, and what the row said before and why it changed stay beside it, because a bill questioned in
the autumn is answered by the trail rather than by anybody's memory.

With rebilling, each issued interval touched by the dial is repriced at its
own terms. A paid invoice can leave the owner with a refundable balance.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain import correction_core
from sliphaven.spec.entities import MeterReading
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.meters import MeterRepository


@dataclass(frozen=True, slots=True)
class Correction:
    """The reading as it now stands, what it said before, and what the bill moved by."""

    reading: MeterReading
    was_kwh_milli: int
    adjustments: dict[str, int]
    invoice: str | None = None

    @property
    def difference_kwh_milli(self) -> int:
        """How much consumption the correction moved, positive when it went up."""
        return self.reading.kwh_milli - self.was_kwh_milli

    @property
    def rebilled_cents(self) -> int:
        """What the invoice moved by, positive when the owner owes more."""
        return self.reading.rebill_cents

    @property
    def rebilled(self) -> bool:
        """True when the correction reached a bill that had already gone out."""
        return self.reading.rebill_cents != 0


def correct_reading(
    connection: sqlite3.Connection,
    clock: Clock,
    reading_id: str,
    *,
    kwh_milli: int,
    reason: str,
    on: date,
    actor: str,
    rebill: bool = False,
    accept_legacy: bool = False,
) -> Correction:
    """Replace the figure on one reading, moving the invoice when the month was already billed."""
    clean = correction_core.check_reason(reason)
    correction_core.check_day(on, clock)
    with transaction(connection):
        readings = MeterRepository(connection, clock)
        reading = readings.get(reading_id)
        adjustments = correction_core.correct_intervals(
            connection,
            clock,
            reading,
            correction_core.POWER,
            kwh_milli,
            on=on,
            actor=actor,
            reason=clean,
            rebill=rebill,
            accept_legacy=accept_legacy,
        )
        moved = sum(adjustments.values())
        corrected = readings.correct(
            reading.id,
            kwh_milli=kwh_milli,
            reason=clean,
            on=on,
            actor=actor,
            rebill_cents=moved,
            adjustments=adjustments,
        )
    return Correction(
        reading=corrected,
        was_kwh_milli=reading.kwh_milli,
        adjustments=adjustments,
        invoice=next(iter(adjustments), None),
    )
