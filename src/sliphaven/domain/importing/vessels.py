"""Importing vessels from a spreadsheet.

Every row needs the owner it belongs to. The owner is looked up by name once per
file rather than per row, so a thousand-row file costs one query for the owners
rather than a thousand.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import SliphavenError
from sliphaven.lengths import parse_metres
from sliphaven.spec.enums import VesselType
from sliphaven.store.repositories.owners import OwnerRepository
from sliphaven.store.repositories.vessels import VesselRepository

COLUMNS = ("owner", "name", "registration", "loa", "beam", "draft", "type")


def import_vessels(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Create one vessel per row, attaching each to its owner by name."""
    owners = {
        owner.name.casefold(): owner.id for owner in OwnerRepository(connection, clock).list_all()
    }
    repository = VesselRepository(connection, clock)
    known = {vessel.registration for vessel in repository.list_all()}
    return run_import(
        connection,
        kind="vessel",
        dry_run=dry_run,
        work=lambda: _create_rows(repository, path, actor, owners, known),
    )


def _create_rows(
    repository: VesselRepository,
    path: Path,
    actor: str,
    owners: dict[str, str],
    known: set[str],
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        values = row.values
        registration = values.get("registration", "").upper()
        if registration in known:
            skipped += 1
            continue
        owner_id = owners.get(values.get("owner", "").casefold())
        if owner_id is None:
            failures.append(
                RowFailure(
                    line=row.line,
                    reason=f"no owner named {values.get('owner', '')!r} is on file",
                    code="input.not_found",
                )
            )
            continue
        try:
            vessel = repository.create(
                owner_id=owner_id,
                name=values.get("name", ""),
                registration=registration,
                loa_mm=parse_metres(values.get("loa", "")),
                beam_mm=parse_metres(values.get("beam", "")),
                draft_mm=parse_metres(values.get("draft", "")),
                vessel_type=VesselType.parse(values.get("type", ""), field="type"),
                actor=actor,
            )
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=error.message, code=error.code))
            continue
        known.add(vessel.registration)
        created.append(vessel.id)
    return created, failures, skipped
