"""A meter reading that was keyed wrong.

A reading is the only source of metered power, so a wrong figure is a wrong bill. The correction
does not delete the row: the reading keeps its day and its agreement, the new number replaces the
old, and what the row said before and why it changed stay beside it, because a bill questioned in
the autumn is answered by the trail rather than by anybody's memory.

A month that has already been billed is the case that moves money. Without `rebill` it is refused,
because the bill would say one thing and the meter another. With `rebill` the invoice moves by the
same consumption at the rate it already charged, as a charge when the reading went up and a credit
note when it went down. A settled invoice is refused either way: there is nothing left to adjust,
and the difference belongs to a refund.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from sliphaven.clock import Clock
from sliphaven.domain import correction_core
from sliphaven.errors import ConflictError
from sliphaven.spec.entities import MeterReading
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.meters import MeterRepository


@dataclass(frozen=True, slots=True)
class Correction:
    """The reading as it now stands, what it said before, and what the bill moved by."""

    reading: MeterReading
    was_kwh_milli: int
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
) -> Correction:
    """Replace the figure on one reading, moving the invoice when the month was already billed."""
    clean = correction_core.check_reason(reason)
    correction_core.check_day(on, clock)
    with transaction(connection):
        readings = MeterRepository(connection, clock)
        reading = readings.get(reading_id)
        billed = correction_core.billed_invoice(connection, reading)
        if billed is not None and not rebill:
            raise ConflictError(
                "that month is already billed; pass --rebill to move the invoice too",
                invoice=billed[0],
                month=billed[1],
            )
        moved = 0
        if billed is not None:
            moved = correction_core.move_the_bill(
                connection,
                clock,
                billed[0],
                spec=correction_core.POWER,
                note=f"corrected meter reading of {reading.read_on.isoformat()}: {clean}",
                moved=kwh_milli - reading.kwh_milli,
                on=on,
                actor=actor,
            )
        corrected = readings.correct(
            reading.id,
            kwh_milli=kwh_milli,
            reason=clean,
            on=on,
            actor=actor,
            rebill_cents=moved,
        )
    return Correction(
        reading=corrected,
        was_kwh_milli=reading.kwh_milli,
        invoice=None if billed is None else billed[0],
    )
