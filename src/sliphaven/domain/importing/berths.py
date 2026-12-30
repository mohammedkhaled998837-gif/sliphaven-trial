"""Importing a dock's berths from the sheet the yard measured them on.

A season's berths arrive as a spreadsheet from whoever walked the pontoons with a tape: code, class,
length, beam, depth, the power post. Typing sixty of them by hand is how a dock ends up with one
berth at the wrong length and a boat that cannot be placed on it. Rows are matched by dock code and
berth code, so the same sheet can be run again after a correction without doubling the dock.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import SliphavenError
from sliphaven.spec.enums import BerthClass
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository

COLUMNS = ("dock", "code", "class", "length_m", "beam_m")

#: Metres in a millimetre: the sheet is measured in metres, the yard stores millimetres.
_MM_PER_M = Decimal(1000)

#: A berth longer than this is a typo in the sheet rather than a berth.
LONGEST_M = Decimal(120)

#: The shortest a berth can be and still take a boat anybody keeps on a mooring.
SHORTEST_M = Decimal("2.5")


def _metres(values: dict[str, str], column: str) -> tuple[int | None, str | None]:
    """One measured figure in metres, as millimetres, or the reason it cannot be read."""
    raw = values.get(column, "").strip()
    if not raw:
        return None, None
    try:
        metres = Decimal(raw)
    except InvalidOperation:
        return None, f"{column} is not a number: {raw}"
    if metres < SHORTEST_M or metres > LONGEST_M:
        return None, f"{column} is out of range: {raw}"
    return int(metres * _MM_PER_M), None


def _whole(values: dict[str, str], column: str) -> tuple[int, str | None]:
    """An optional whole number on the sheet, zero when the column is empty."""
    raw = values.get(column, "").strip()
    if not raw:
        return 0, None
    try:
        number = Decimal(raw)
    except InvalidOperation:
        return 0, f"{column} is not a number: {raw}"
    if number < 0 or number > 1000:
        return 0, f"{column} is out of range: {raw}"
    return int(number), None


def _water(values: dict[str, str]) -> bool:
    """Whether the row says the berth has a water point."""
    return values.get("water", "").strip().lower() in {"1", "yes", "true", "y"}


def import_berths(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Create one berth per row on the dock the row names."""
    docks = {dock.code.casefold(): dock.id for dock in DockRepository(connection, clock).list_all()}
    berths = BerthRepository(connection, clock)
    known = {(berth.dock_id, berth.code.casefold()) for berth in berths.list_all()}
    return run_import(
        connection,
        kind="berth",
        dry_run=dry_run,
        work=lambda: _create_rows(berths, path, actor, docks, known),
    )


def _create_rows(
    berths: BerthRepository,
    path: Path,
    actor: str,
    docks: dict[str, str],
    known: set[tuple[str, str]],
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        values = row.values
        dock_code = values.get("dock", "").strip().casefold()
        code = values.get("code", "").strip()
        dock_id = docks.get(dock_code)
        if dock_id is None:
            failures.append(
                RowFailure(line=row.line, reason=f"no dock with the code {dock_code}", code="dock")
            )
            continue
        if (dock_id, code.casefold()) in known:
            skipped += 1
            continue
        length, length_problem = _metres(values, "length_m")
        beam, beam_problem = _metres(values, "beam_m")
        depth, depth_problem = _metres(values, "depth_m")
        power, power_problem = _whole(values, "power_amps")
        problem = length_problem or beam_problem or depth_problem or power_problem
        if problem is not None:
            failures.append(RowFailure(line=row.line, reason=problem, code="measure"))
            continue
        if length is None or beam is None:
            failures.append(
                RowFailure(
                    line=row.line, reason="a berth needs a length and a beam", code="measure"
                )
            )
            continue
        try:
            berth = berths.create(
                dock_id=dock_id,
                code=code,
                berth_class=BerthClass.parse(values.get("class", "")),
                length_mm=length,
                beam_mm=beam,
                depth_mm=depth or 0,
                power_amps=power,
                has_water=_water(values),
                actor=actor,
            )
        except (SliphavenError, ValueError) as error:
            failures.append(RowFailure(line=row.line, reason=str(error), code="row"))
            continue
        created.append(berth.id)
        known.add((dock_id, code.casefold()))
    return created, failures, skipped
