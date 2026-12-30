"""Electricity meter readings, the only source of metered power billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.domain import correction_core
from sliphaven.errors import ConflictError, NotFoundError, ValidationError
from sliphaven.ids import new_id
from sliphaven.periods import DateRange
from sliphaven.spec.entities import MeterReading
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
    "id, berth_id, contract_id, stay_id, read_on, kwh_milli, created_at,"
    " previous_kwh_milli, corrected_on, correct_reason, rebill_cents"
)


def _to_reading(row: sqlite3.Row) -> MeterReading:
    return MeterReading(
        id=text(row, "id"),
        berth_id=text(row, "berth_id"),
        contract_id=opt_text(row, "contract_id"),
        stay_id=opt_text(row, "stay_id"),
        read_on=date.fromisoformat(text(row, "read_on")),
        kwh_milli=integer(row, "kwh_milli"),
        created_at=text(row, "created_at"),
        previous_kwh_milli=opt_integer(row, "previous_kwh_milli"),
        corrected_on=_opt_day(row, "corrected_on"),
        correct_reason=opt_text(row, "correct_reason") or "",
        rebill_cents=integer(row, "rebill_cents"),
    )


def _opt_day(row: sqlite3.Row, column: str) -> date | None:
    """A stored day, or nothing when the column has never been written."""
    value = opt_text(row, column)
    return date.fromisoformat(value) if value else None


class MeterRepository(Audited):
    def record(
        self,
        *,
        berth_id: str,
        read_on: date,
        kwh_milli: int,
        contract_id: str | None = None,
        stay_id: str | None = None,
        actor: str,
    ) -> MeterReading:
        actor = require_actor(actor)
        if kwh_milli < 0:
            raise ValidationError("a meter reading cannot be negative", given=kwh_milli)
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
        previous = self._neighbour(berth_id, contract_id, stay_id, read_on, before=True)
        if previous is not None and int(previous["amount"]) > kwh_milli:
            # A meter counts up. A lower reading after a higher one is a typo that
            # would under-bill the owner for every unit between the two, and the
            # office would not see it until the boat left.
            raise ConflictError(
                "a reading cannot be lower than the one before it",
                berth_id=berth_id,
                given_kwh_milli=kwh_milli,
                previous_kwh_milli=int(previous["amount"]),
                previous_read_on=str(previous["read_on"]),
            )
        if self._row(
            "SELECT 1 FROM meter_readings WHERE berth_id = ? AND read_on = ? "
            "AND contract_id IS ? AND stay_id IS ?",
            (berth_id, read_on.isoformat(), contract_id, stay_id),
        ):
            raise ConflictError(
                "a reading already exists for that berth, day and agreement",
                berth_id=berth_id,
                read_on=read_on.isoformat(),
            )
        reading = MeterReading(
            id=new_id("mtr", now=self._clock.now()),
            berth_id=berth_id,
            contract_id=contract_id,
            stay_id=stay_id,
            read_on=read_on,
            kwh_milli=kwh_milli,
            created_at=self._clock.now().isoformat(),
        )
        self._connection.execute(
            "INSERT INTO meter_readings (id, berth_id, contract_id, stay_id, read_on,"
            " kwh_milli, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                reading.id,
                reading.berth_id,
                reading.contract_id,
                reading.stay_id,
                reading.read_on.isoformat(),
                reading.kwh_milli,
                reading.created_at,
            ),
        )
        self.audit(
            "meter.record",
            "meter_reading",
            reading.id,
            {"berth_id": berth_id, "read_on": read_on.isoformat(), "kwh_milli": kwh_milli},
            actor=actor,
        )
        return reading

    def correct(
        self,
        reading_id: str,
        *,
        kwh_milli: int,
        reason: str,
        on: date,
        actor: str,
        rebill_cents: int = 0,
    ) -> MeterReading:
        """Write a new number on a reading that was keyed wrong, keeping what it said before.

        The row keeps its day and its agreement, so the interval it covers does not move: only the
        figure changes, and the previous figure and the reason stay beside it for the next bill.
        """
        actor = require_actor(actor)
        if kwh_milli < 0:
            raise ValidationError("a meter reading cannot be negative", given=kwh_milli)
        reading = self.get(reading_id)
        if reading.corrected:
            raise ConflictError(
                "that reading has already been corrected",
                reading_id=reading.id,
                corrected_on=reading.corrected_on.isoformat() if reading.corrected_on else "",
            )
        before = self._neighbour(
            reading.berth_id, reading.contract_id, reading.stay_id, reading.read_on, before=True
        )
        after = self._neighbour(
            reading.berth_id, reading.contract_id, reading.stay_id, reading.read_on, before=False
        )
        if before is not None and int(before["amount"]) > kwh_milli:
            raise ConflictError(
                "a reading cannot be lower than the one before it",
                given_kwh_milli=kwh_milli,
                previous_kwh_milli=int(before["amount"]),
                previous_read_on=str(before["read_on"]),
            )
        if after is not None and int(after["amount"]) < kwh_milli:
            raise ConflictError(
                "a reading cannot be higher than the one after it",
                given_kwh_milli=kwh_milli,
                next_kwh_milli=int(after["amount"]),
                next_read_on=str(after["read_on"]),
            )
        self._connection.execute(
            "UPDATE meter_readings SET kwh_milli = ?, previous_kwh_milli = ?,"
            " corrected_on = ?, correct_reason = ?, rebill_cents = ? WHERE id = ?",
            (
                kwh_milli,
                reading.kwh_milli,
                on.isoformat(),
                reason,
                rebill_cents,
                reading.id,
            ),
        )
        self.audit(
            "meter.correct",
            "meter_reading",
            reading.id,
            {
                "berth_id": reading.berth_id,
                "read_on": reading.read_on.isoformat(),
                "was_kwh_milli": reading.kwh_milli,
                "now_kwh_milli": kwh_milli,
                "reason": reason,
            },
            actor=actor,
        )
        return self.get(reading.id)

    def _neighbour(
        self,
        berth_id: str,
        contract_id: str | None,
        stay_id: str | None,
        read_on: date,
        *,
        before: bool,
    ) -> sqlite3.Row | None:
        """The reading on the same meter either side of one day, or nothing when there is none."""
        return correction_core.neighbour(
            self._connection,
            correction_core.POWER,
            berth_id=berth_id,
            contract_id=contract_id,
            stay_id=stay_id,
            read_on=read_on,
            before=before,
        )

    def get(self, reading_id: str) -> MeterReading:
        row = self._row(f"SELECT {_COLUMNS} FROM meter_readings WHERE id = ?", (reading_id,))
        if row is None:
            raise NotFoundError("no meter reading with that id", reading_id=reading_id)
        return _to_reading(row)

    def list_for_contract(self, contract_id: str) -> list[MeterReading]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM meter_readings WHERE contract_id = ? ORDER BY read_on",
            (contract_id,),
        )
        return [_to_reading(row) for row in rows]

    def list_for_berth(self, berth_id: str) -> list[MeterReading]:
        """Every reading on one berth, oldest first, whatever agreement it was for."""
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM meter_readings WHERE berth_id = ? ORDER BY read_on, id",
            (berth_id,),
        )
        return [_to_reading(row) for row in rows]

    def list_for_stay(self, stay_id: str) -> list[MeterReading]:
        rows = self._rows(
            f"SELECT {_COLUMNS} FROM meter_readings WHERE stay_id = ? ORDER BY read_on",
            (stay_id,),
        )
        return [_to_reading(row) for row in rows]

    def totals_for_period(self, *, subject_kind: str, period: DateRange) -> dict[str, int]:
        """Total per subject, in one query, for the agreements that have readings."""
        return totals_by_subject(
            self._connection,
            table="meter_readings",
            quantity="kwh_milli",
            subject_kind=subject_kind,
            period=period,
            noun="meter",
        )
