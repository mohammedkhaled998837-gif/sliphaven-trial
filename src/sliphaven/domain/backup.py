"""A copy of the marina's book that is worth keeping.

A SQLite file copied while the tool is running is a file that may be half-written. This asks SQLite
for a consistent snapshot instead, checks it opens, checks the schema it carries, and counts what is
in it, so the office knows the copy is a book and not a fragment.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from sliphaven.errors import StorageError
from sliphaven.store.connection import connect

_COUNTED = (
    ("owners", "SELECT count(*) FROM owners"),
    ("vessels", "SELECT count(*) FROM vessels"),
    ("contracts", "SELECT count(*) FROM contracts"),
    ("stays", "SELECT count(*) FROM stays"),
    ("invoices", "SELECT count(*) FROM invoices"),
    ("payments", "SELECT count(*) FROM payments"),
)


@dataclass(frozen=True, slots=True)
class Backup:
    """A snapshot that has been opened and counted."""

    path: Path
    bytes: int
    schema_version: int
    rows: dict[str, int]

    @property
    def total_rows(self) -> int:
        return sum(self.rows.values())


def take_backup(connection: sqlite3.Connection, destination: Path) -> Backup:
    """Write a consistent snapshot of the book and prove it opens.

    ``VACUUM INTO`` writes a compacted copy from a read transaction, which is the only copy of a
    live SQLite database that is safe to hand to somebody.
    """
    target = Path(destination).expanduser()
    if target.exists():
        raise StorageError(
            "a backup will not overwrite a file that is already there", path=str(target)
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    connection.execute("VACUUM INTO ?", (str(target),))
    copy = connect(target, create=False)
    try:
        check = copy.execute("PRAGMA integrity_check").fetchone()
        if check is None or str(check[0]) != "ok":
            raise StorageError("the backup did not pass the integrity check", path=str(target))
        version = copy.execute("SELECT max(version) FROM schema_migrations").fetchone()
        rows = {name: int(copy.execute(statement).fetchone()[0]) for name, statement in _COUNTED}
    finally:
        copy.close()
    return Backup(
        path=target,
        bytes=target.stat().st_size,
        schema_version=int(version[0]) if version is not None else 0,
        rows=rows,
    )
