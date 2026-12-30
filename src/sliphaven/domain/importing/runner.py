"""The transaction and dry-run frame every importer runs inside.

Four importers open the same transaction, take the same savepoint when the run
is a dry one, roll it back in a `finally`, and build the same result. Writing
that four times is how a dry run ends up implemented three ways and one of them
keeps its rows. It lives here once.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import Final

from sliphaven.domain.importing.result import ImportResult, RowFailure
from sliphaven.store.connection import transaction

#: The savepoints this frame is allowed to name. SQLite takes a savepoint name as an identifier
#: and cannot bind it, so the name goes into the statement as text: the allowlist is what keeps
#: that from ever being a value that came from a file.
SAVEPOINTS: Final = ("import_dry_run",)

SAVEPOINT = SAVEPOINTS[0]


def savepoint(name: str) -> str:
    """The savepoint statement for a name this module declared, and nothing else."""
    if name not in SAVEPOINTS:
        raise ValueError(f"savepoint {name!r} is not one this frame declares")
    return name


def run_import(
    connection: sqlite3.Connection,
    *,
    kind: str,
    dry_run: bool,
    work: Callable[[], tuple[list[str], list[RowFailure], int]],
) -> ImportResult:
    """Run one import's row loop, keeping nothing when it is a dry run.

    The row loop reports what it created, what it refused and how many rows it
    skipped; the frame turns that into the result the command prints.
    """
    with transaction(connection):
        if dry_run:
            connection.execute("SAVEPOINT " + savepoint(SAVEPOINT))
        try:
            created, failures, skipped = work()
        finally:
            if dry_run:
                connection.execute("ROLLBACK TO SAVEPOINT " + savepoint(SAVEPOINT))
                connection.execute("RELEASE SAVEPOINT " + savepoint(SAVEPOINT))
    return ImportResult(
        kind=kind,
        created=tuple(created),
        failures=tuple(failures),
        dry_run=dry_run,
        skipped=skipped,
    )
