"""Importing the month's meter readings from the dock clipboard.

Dock staff walk the pontoons and write down three things: the berth, the day and
the consumption on the dial. They do not know contract or stay ids, so the
importer finds the agreement that was on that berth that day.

A berth with two agreements on the same day is not something the office can
settle from a spreadsheet, so that row is refused rather than guessed at, and a
reading already on file counts as skipped so the same file can be run twice.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.dials import DuplicateReading
from sliphaven.domain.importing.csv_files import parse_day, read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import NotFoundError, SliphavenError, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Contract, Stay
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.berth_days import BerthMove, berth_moves, berths_on
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.contracts import ContractRepository
from sliphaven.store.repositories.meters import MeterRepository
from sliphaven.store.repositories.stays import StayRepository

COLUMNS = ("berth", "date", "kwh")
MILLI = Decimal(1000)
FINEST = Decimal("0.001")
STAYING = (StayStatus.PLANNED, StayStatus.CHECKED_IN)


@dataclass(frozen=True, slots=True)
class BerthBook:
    """Who was on which berth, loaded once for the whole file."""

    berth_ids: dict[str, str]
    contracts: tuple[Contract, ...]
    stays: tuple[Stay, ...]
    moves: dict[str, list[BerthMove]] = field(default_factory=dict)

    def berth_id(self, code: str) -> str:
        found = self.berth_ids.get(code.strip().casefold())
        if found is None:
            raise NotFoundError("no berth has that code", berth=code)
        return found

    def agreement_on(self, berth_id: str, day: date) -> tuple[str | None, str | None]:
        """The contract or the stay that held the berth that day."""
        contracts = [item for item in self.contracts if self._lay_on(item, berth_id, day)]
        stays = [item for item in self.stays if self._lay_on(item, berth_id, day)]
        if max(len(contracts), len(stays)) > 1:
            raise ValidationError(
                "one boat left that berth and another took it on that day; "
                "record this one with --contract or --stay",
                day=day.isoformat(),
                agreements=[item.id for item in contracts] + [item.id for item in stays],
            )
        if contracts and stays:
            raise ValidationError(
                "both a contract and a stay claim that berth on that day",
                day=day.isoformat(),
                contracts=[item.id for item in contracts],
                stays=[item.id for item in stays],
            )
        if contracts:
            return contracts[0].id, None
        if stays:
            return None, stays[0].id
        raise NotFoundError("nothing was on that berth on that day", day=day.isoformat())

    def _lay_on(self, item: Contract | Stay, berth_id: str, day: date) -> bool:
        return item.period.contains(day) and berth_id in berths_on(
            self.moves.get(item.id, []), item.berth_id, day
        )


def import_readings(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Record one reading per row against the agreement on that berth that day."""
    book = _load(connection, clock)
    meters = MeterRepository(connection, clock)
    return run_import(
        connection,
        kind="reading",
        dry_run=dry_run,
        work=lambda: _apply_rows(meters, path, book, actor),
    )


def _load(connection: sqlite3.Connection, clock: Clock) -> BerthBook:
    berths = BerthRepository(connection, clock).list_all()
    contracts = ContractRepository(connection, clock).for_billing(DateRange(date.min, date.max))
    stays = StayRepository(connection, clock).list_all()
    return BerthBook(
        berth_ids={berth.code.casefold(): berth.id for berth in berths},
        contracts=tuple(contracts),
        stays=tuple(item for item in stays if item.status in STAYING),
        moves=berth_moves(connection),
    )


def _apply_rows(
    meters: MeterRepository,
    path: Path,
    book: BerthBook,
    actor: str,
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        try:
            created.append(_record_one(meters, book, row.values, actor))
        except DuplicateReading:
            skipped += 1
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=error.message, code=error.code))
    return created, failures, skipped


def _record_one(
    meters: MeterRepository,
    book: BerthBook,
    values: dict[str, str],
    actor: str,
) -> str:
    berth_id = book.berth_id(values["berth"])
    day = parse_day(values["date"])
    contract_id, stay_id = book.agreement_on(berth_id, day)
    reading = meters.record(
        berth_id=berth_id,
        read_on=day,
        kwh_milli=kwh_milli(values["kwh"]),
        contract_id=contract_id,
        stay_id=stay_id,
        actor=actor,
    )
    return reading.id


def kwh_milli(raw: str) -> int:
    """Thousandths of a kWh from what is written on the clipboard."""
    text = raw.strip().replace(" ", "").replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError("that reading is not a number", given=raw) from exc
    if value < 0:
        raise ValidationError("a meter reading cannot be negative", given=raw)
    if value != value.quantize(FINEST):
        raise ValidationError("a meter reading carries at most three decimals", given=raw)
    return int(value * MILLI)
