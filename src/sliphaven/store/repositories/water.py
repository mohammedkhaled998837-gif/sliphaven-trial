"""Water readings: litres through a berth's meter, the source of metered water."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.domain import correction_core
from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import WaterReading
from sliphaven.store.repositories.common import (
    Audited,
    integer,
    opt_integer,
    opt_text,
    require_actor,
    require_billable_agreement,
    require_reading_on_agreement,
    text,
    totals_by_subject,
)

_COLUMNS = (
    "id, berth_id, contract_id, stay_id, read_on, litres, created_at,"
    " previous_litres, corrected_on, correct_reason, rebill_cents"
)


def _to_reading(row: sqlite3.Row) -> WaterReading:
    return WaterReading(
        id=text(row, "id"),
        berth_id=text(row, "berth_id"),
        contract_id=opt_text(row, "contract_id"),
        stay_id=opt_text(row, "stay_id"),
        read_on=date.fromisoformat(text(row, "read_on")),
        litres=integer(row, "litres"),
        created_at=text(row, "created_at"),
        previous_litres=opt_integer(row, "previous_litres"),
        corrected_on=_opt_day(row, "corrected_on"),
        correct_reason=opt_text(row, "correct_reason") or "",
        rebill_cents=integer(row, "rebill_cents"),
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    """A stored day, or nothing when the column has never been written."""
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


class WaterReadingRepository(Audited):
    def record(
        self,
        *,
        berth_id: str,
        read_on: date,
        litres: int,
        contract_id: str | None = None,
        stay_id: str | None = None,
        actor: str,
    ) -> WaterReading:
        actor = require_actor(actor)
        if litres < 0:
            raise ValidationError("a water reading cannot be negative", given=litres)
        if (contract_id is None) == (stay_id is None):
            raise ValidationError("a reading belongs to exactly one contract or stay")
        require_billable_agreement(
            self._connection, self._clock, contract_id=contract_id, stay_id=stay_id
        )
        require_reading_on_agreement(
            self._connection,
            self._clock,
            contract_id=contract_id,
            stay_id=stay_id,
            read_on=read_on,
        )
        previous = self._row(
            "SELECT litres, read_on FROM water_readings WHERE berth_id = ? "
            "AND contract_id IS ? AND stay_id IS ? AND read_on < ? "
            "ORDER BY read_on DESC LIMIT 1",
            (berth_id, contract_id, stay_id, read_on.isoformat()),
        )
        if previous is not None and int(previous["litres"]) > litres:
            # The same rule as the power meter: water does not un-flow, and a lower
            # reading after a higher one is a typo that under-bills.
            raise ConflictError(
                "a reading cannot be lower than the one before it",
                berth_id=berth_id,
                given_litres=litres,
                previous_litres=int(previous["litres"]),
                previous_read_on=str(previous["read_on"]),
            )
        if self._row(
            "SELECT 1 FROM water_readings WHERE berth_id = ? AND read_on = ? "
            "AND contract_id IS ? AND stay_id IS ?",
            (berth_id, read_on.isoformat(), contract_id, stay_id),
        ):
            raise ConflictError(
                "a water reading already exists for that berth, day and agreement",
                berth_id=berth_id,
                read_on=read_on.isoformat(),
            )
        reading = WaterReading(
            id=new_id("wtr", now=self._clock.now()),
            berth_id=berth_id,
            contract_id=contract_id,
            stay_id=stay_id,
            read_on=read_on,
            litres=litres,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO water_readings (id, berth_id, contract_id, stay_id, read_on,"
            " litres, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reading.id,
                reading.berth_id,
                reading.contract_id,
                reading.stay_id,
                reading.read_on.isoformat(),
                reading.litres,
                reading.created_at,
            ),
        )
        self.audit(
            "water.record",
            "water_reading",
            reading.id,
            {"berth_id": berth_id, "read_on": read_on.isoformat(), "litres": litres},
            actor=actor,
        )
        return reading

    def correct(
        self,
        reading_id: str,
        *,
        litres: int,
        reason: str,
        on: date,
        actor: str,
        rebill_cents: int = 0,
    ) -> WaterReading:
        """Write a new number on a water reading that was keyed wrong, keeping what it said before.

        The row keeps its day and its agreement, so the interval it covers does not move: only the
        figure changes, and the previous figure and the reason stay beside it for the next bill.
        """
        actor = require_actor(actor)
        if litres < 0:
            raise ValidationError("a water reading cannot be negative", given=litres)
        reading = self.get(reading_id)
        if reading.corrected:
            raise ConflictError(
                "that reading has already been corrected",
                reading_id=reading.id,
                corrected_on=reading.corrected_on.isoformat() if reading.corrected_on else "",
            )
        before = correction_core.neighbour(
            self._connection,
            correction_core.WATER,
            berth_id=reading.berth_id,
            contract_id=reading.contract_id,
            stay_id=reading.stay_id,
            read_on=reading.read_on,
            before=True,
        )
        after = correction_core.neighbour(
            self._connection,
            correction_core.WATER,
            berth_id=reading.berth_id,
            contract_id=reading.contract_id,
            stay_id=reading.stay_id,
            read_on=reading.read_on,
            before=False,
        )
        correction_core.check_ladder(correction_core.WATER, litres, before=before, after=after)
        self._connection.execute(
            "UPDATE water_readings SET litres = ?, previous_litres = ?,"
            " corrected_on = ?, correct_reason = ?, rebill_cents = ? WHERE id = ?",
            (litres, reading.litres, on.isoformat(), reason, rebill_cents, reading.id),
        )
        self.audit(
            "water.correct",
            "water_reading",
            reading.id,
            {
                "berth_id": reading.berth_id,
                "read_on": reading.read_on.isoformat(),
                "was_litres": reading.litres,
                "now_litres": litres,
                "reason": reason,
            },
            actor=actor,
        )
        return self.get(reading.id)

    def get(self, reading_id: str) -> WaterReading:
        row = self._row(f"SELECT {_COLUMNS} FROM water_readings WHERE id = ?", (reading_id,))
        if row is None:
            raise NotFoundError("no water reading with that id", reading_id=reading_id)
        return _to_reading(row)

    def list_for_contract(self, contract_id: str) -> list[WaterReading]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM water_readings WHERE contract_id = ? ORDER BY read_on",
            (contract_id,),
        )
        return [_to_reading(row) for row in rows]

    def list_for_stay(self, stay_id: str) -> list[WaterReading]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM water_readings WHERE stay_id = ? ORDER BY read_on",
            (stay_id,),
        )
        return [_to_reading(row) for row in rows]

    def litres_for_stay(self, stay_id: str) -> int:
        """Everything the meter saw for one stay, in litres."""
        return sum(reading.litres for reading in self.list_for_stay(stay_id))

    def totals_for_period(self, *, subject_kind: str, period: DateRange) -> dict[str, int]:
        """Total per subject, in one query, for the agreements that have readings."""
        return totals_by_subject(
            self._connection,
            table="water_readings",
            quantity="litres",
            subject_kind=subject_kind,
            period=period,
            noun="water",
        )
