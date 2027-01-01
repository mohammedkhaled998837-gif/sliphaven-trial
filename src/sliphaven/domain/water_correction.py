"""A water reading that was keyed wrong.

Water is the same problem as power with a different meter: the figure is the only source of metered
water, a wrong one bills the owner for water nobody used, and the correction keeps the row, its day
and its reason. The rules live once, in the correction core; this is the water side of them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain import correction_core
from sliphaven.spec.entities import WaterReading
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.water import WaterReadingRepository


@dataclass(frozen=True, slots=True)
class WaterCorrection:
    """The water reading as it now stands, what it said before, and what the bill moved by."""

    reading: WaterReading
    was_litres: int
    adjustments: dict[str, int]
    invoice: str | None = None

    @property
    def difference_litres(self) -> int:
        """How much water the correction moved, positive when it went up."""
        return self.reading.litres - self.was_litres

    @property
    def rebilled_cents(self) -> int:
        """What the invoice moved by, positive when the owner owes more."""
        return self.reading.rebill_cents

    @property
    def rebilled(self) -> bool:
        """True when the correction reached a bill that had already gone out."""
        return self.reading.rebill_cents != 0


def correct_water_reading(
    connection: sqlite3.Connection,
    clock: Clock,
    reading_id: str,
    *,
    litres: int,
    reason: str,
    on: date,
    actor: str,
    rebill: bool = False,
    accept_legacy: bool = False,
) -> WaterCorrection:
    """Replace the figure on one water reading, moving the invoice when it was already billed."""
    clean = correction_core.check_reason(reason)
    correction_core.check_day(on, clock)
    with transaction(connection):
        readings = WaterReadingRepository(connection, clock)
        reading = readings.get(reading_id)
        adjustments = correction_core.correct_intervals(
            connection,
            clock,
            reading,
            correction_core.WATER,
            litres,
            on=on,
            actor=actor,
            reason=clean,
            rebill=rebill,
            accept_legacy=accept_legacy,
        )
        moved = sum(adjustments.values())
        corrected = readings.correct(
            reading.id,
            litres=litres,
            reason=clean,
            on=on,
            actor=actor,
            rebill_cents=moved,
            adjustments=adjustments,
        )
    return WaterCorrection(
        reading=corrected,
        was_litres=reading.litres,
        adjustments=adjustments,
        invoice=next(iter(adjustments), None),
    )
