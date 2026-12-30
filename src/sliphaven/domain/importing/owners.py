"""Importing owners from a spreadsheet.

A dry run creates the rows inside a savepoint and rolls the savepoint back, so
the operator sees exactly what a real run would do without the database keeping
any of it.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sliphaven.clock import Clock
from sliphaven.domain.importing.csv_files import read_rows
from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.domain.importing.runner import run_import
from sliphaven.errors import SliphavenError
from sliphaven.store.repositories.owners import OwnerRepository

COLUMNS = ("name",)


def import_owners(
    connection: sqlite3.Connection,
    clock: Clock,
    path: Path,
    *,
    actor: str,
    dry_run: bool = False,
) -> ImportResult:
    """Create one owner per row; report every row that could not be used."""
    repository = OwnerRepository(connection, clock)
    known = {owner.name.casefold() for owner in repository.list_all()}
    return run_import(
        connection,
        kind="owner",
        dry_run=dry_run,
        work=lambda: _create_rows(repository, path, actor, known),
    )


def _create_rows(
    repository: OwnerRepository,
    path: Path,
    actor: str,
    known: set[str],
) -> tuple[list[str], list[RowFailure], int]:
    created: list[str] = []
    failures: list[RowFailure] = []
    skipped = 0
    for row in read_rows(path, COLUMNS):
        name = row.values.get("name", "")
        if name.casefold() in known:
            skipped += 1
            continue
        try:
            owner = repository.create(
                name=name,
                email=row.values.get("email") or None,
                phone=row.values.get("phone") or None,
                tax_id=row.values.get("tax_id") or None,
                billing_address=row.values.get("address") or None,
                actor=actor,
            )
        except SliphavenError as error:
            failures.append(RowFailure(line=row.line, reason=error.message, code=error.code))
            continue
        known.add(owner.name.casefold())
        created.append(owner.id)
    return created, failures, skipped
