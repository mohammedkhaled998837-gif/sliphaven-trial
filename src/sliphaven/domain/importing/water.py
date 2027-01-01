"""Importing the month's water readings from the same clipboard as the power ones.

Dock staff walk a pontoon once and write down both dials. The power sheet already comes in; this
reads the other column, finds the agreement that was on the berth that day the same way, and refuses
the rows it cannot settle instead of guessing at them.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.dials import DuplicateReading
from sliphaven.domain.importing.csv_files import parse_day, read_rows
from sliphaven.domain.importing.readings import BerthBook, _load
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import SliphavenError, ValidationError
from sliphaven.store.repositories.water import WaterReadingRepository

COLUMNS = ("berth", "date", "litres")


def import_water(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Record one water reading per row against the agreement on that berth that day."""
    book = _load(connection, clock)
    readings = WaterReadingRepository(connection, clock)
    return run_import(
        connection,
        kind="water reading",
        dry_run=dry_run,
        work=lambda: _apply_rows(readings, path, book, actor),
    )


def _apply_rows(
    readings: WaterReadingRepository,
    path: Path,
    book: BerthBook,
    actor: str,
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        values = row.values
        try:
            berth_id = book.berth_id(values["berth"])
            day = parse_day(values["date"])
            contract_id, stay_id = book.agreement_on(berth_id, day)
            reading = readings.record(
                berth_id=berth_id,
                read_on=day,
                litres=_litres(values["litres"]),
                contract_id=contract_id,
                stay_id=stay_id,
                actor=actor,
            )
        except DuplicateReading:
            skipped += 1
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=error.message, code=error.code))
        else:
            created.append(reading.id)
    return created, failures, skipped


def _litres(raw: str) -> int:
    """A reading off the sheet as whole litres, or the failure the operator can read."""
    try:
        value = Decimal(raw.strip())
    except InvalidOperation as error:
        raise ValidationError("litres is not a number", given=raw) from error
    if value < 0 or value > Decimal(100000):
        raise ValidationError("litres is out of range", given=raw)
    return int(value)
