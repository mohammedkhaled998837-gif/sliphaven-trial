"""A berth that changed meter in the middle of a season.

The meter on a pillar fails, or the yard fits a smart one, and the berth carries on with a new
serial from a day in the middle of the month. Nothing about the bill knows that happened: the
reading on the old meter and the reading the new one starts at are the only record that the month
was split, and without them the next bill reads as a spike on one side of the change and a refund
on the other.

So the closing reading is written as a reading on the day of the change, against whatever
agreement is live on the berth, and the swap itself is kept with both serials and the reason. A
berth with nothing signed on it still gets the swap recorded, because the meter belongs to the
pillar and not to whoever is moored there this month.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from sliphaven.clock import Clock
from sliphaven.errors import ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import MeterReading, MeterSwap
from sliphaven.store.connection import transaction
from sliphaven.store.repositories.berth_days import berth_moves, berths_on
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.meter_swaps import MeterSwapRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository, OccupancyWindow

#: A meter counts in whole kilowatt hours, and the store keeps thousandths.
METER_STEP = 1000


@dataclass(frozen=True, slots=True)
class MeterChange:
    """The swap, the closing reading it wrote, and who that reading was billed to."""

    swap: MeterSwap
    reading: MeterReading | None
    billed_to: str | None

    @property
    def closing(self) -> int:
        """The consumption the old meter ended on, in kWh."""
        return self.swap.closing_kwh_milli // METER_STEP


def swap_meter(
    connection: sqlite3.Connection,
    clock: Clock,
    berth_id: str,
    *,
    on: date,
    old_serial: str,
    new_serial: str,
    closing_kwh: int,
    opening_kwh: int,
    reason: str,
    actor: str,
) -> MeterChange:
    """Record a meter change on a berth and close the old meter's reading on the same day."""
    if on > clock.today():
        raise ValidationError("a meter cannot be swapped on a day that has not happened", given=on)
    if closing_kwh < 0 or opening_kwh < 0:
        raise ValidationError("a meter reading cannot be negative")
    berth = BerthRepository(connection, clock).get(berth_id)
    swaps = MeterSwapRepository(connection, clock)
    if swaps.on_day(berth.id, on) is not None:
        raise ValidationError("that berth already changed meter on that day", berth=berth.code)
    check_swap(
        connection, "meter", berth.id, on, closing_kwh * METER_STEP, opening_kwh * METER_STEP
    )
    live = _live_agreement(connection, clock, berth.id, on)
    with transaction(connection):
        swap = swaps.create(
            berth_id=berth.id,
            swapped_on=on,
            old_serial=old_serial,
            new_serial=new_serial,
            closing_kwh_milli=closing_kwh * METER_STEP,
            opening_kwh_milli=opening_kwh * METER_STEP,
            reason=reason,
            actor=actor,
        )
        reading = None
        if live is not None:
            reading = MeterRepository(connection, clock).record(
                berth_id=berth.id,
                read_on=on,
                kwh_milli=closing_kwh * METER_STEP,
                contract_id=live.ref_id if live.kind == "contract" else None,
                stay_id=live.ref_id if live.kind == "stay" else None,
                actor=actor,
            )
    return MeterChange(swap=swap, reading=reading, billed_to=live.ref_id if live else None)


def _live_agreement(
    connection: sqlite3.Connection,
    clock: Clock,
    berth_id: str,
    on: date,
) -> OccupancyWindow | None:
    """The contract or stay sitting on the berth on the day of the change, if any."""
    windows = OccupancyRepository(connection, clock).windows(DateRange(on, on + timedelta(days=1)))
    moves = berth_moves(connection)
    for window in windows:
        if (
            window.kind in ("contract", "stay")
            and window.is_blocking
            and window.berth_id
            and berth_id in berths_on(moves.get(window.ref_id, []), window.berth_id, on)
        ):
            return window
    return None


def check_swap(
    db: sqlite3.Connection, utility: str, berth: str, day: date, closing: int, opening: int
) -> None:
    from sliphaven.domain.dials import check_successor, neighbours

    if min(closing, opening) < 0:
        raise ValidationError("a dial cannot be negative")
    if db.execute(
        "SELECT 1 FROM dial_points WHERE utility=? AND berth_id=? AND read_on=?",
        (utility, berth, day.isoformat()),
    ).fetchone():
        raise ValidationError("that berth already has a reading or change on this day")
    before, after = neighbours(db, utility, berth, day)
    if before and closing < before["amount"]:
        raise ValidationError("closing dial is below the last reading")
    if after:
        check_successor(db, after)
        if opening > after["amount"]:
            raise ValidationError("opening dial exceeds the following reading")


def swap_water(
    connection: sqlite3.Connection,
    clock: Clock,
    berth: str,
    day: date,
    *,
    closing: int,
    opening: int,
    old_serial: str,
    new_serial: str,
    reason: str,
    actor: str,
) -> str | None:
    """Close the old dial against the occupant and keep both serials on the berth."""
    from sliphaven.store.repositories.water import WaterReadingRepository

    if not old_serial.strip() or not new_serial.strip() or old_serial.strip() == new_serial.strip():
        raise ValidationError("the new water meter needs a different serial")
    with transaction(connection):
        check_swap(connection, "water", berth, day, closing, opening)
        live = _live_agreement(connection, clock, berth, day)
        connection.execute(
            "INSERT INTO water_swaps VALUES(lower(hex(randomblob(16))),?,?,?,?,?,?,?,?)",
            (berth, day.isoformat(), closing, opening, old_serial, new_serial, reason, actor),
        )
        if not live:
            return None
        return (
            WaterReadingRepository(connection, clock)
            .record(
                berth_id=berth,
                read_on=day,
                litres=closing,
                actor=actor,
                contract_id=live.ref_id if live.kind == "contract" else None,
                stay_id=live.ref_id if live.kind == "stay" else None,
            )
            .id
        )
