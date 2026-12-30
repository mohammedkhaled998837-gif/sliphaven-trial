"""Opening the database and owning the transaction boundary.

SQLite is opened in autocommit mode so Sliphaven decides where a transaction
starts. A multi-row write runs inside :func:`transaction`, which takes the write
lock with ``BEGIN IMMEDIATE`` before the first read of the check-then-write
rules, so two processes cannot both see a free berth and both take it. Nested
calls join the outer transaction rather than opening a second one.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sliphaven.errors import StorageError

_BUSY_TIMEOUT_MS = 5000
_FILE_MODE = 0o600
_DIR_MODE = 0o700


def connect(path: Path, *, create: bool = True) -> sqlite3.Connection:
    """Open ``path`` with the pragmas Sliphaven relies on."""
    if not isinstance(path, Path):
        raise StorageError("the database path must be a Path", given=repr(path))
    target = path.expanduser()
    if target.exists() and not create:
        pass
    elif not target.exists():
        if not create:
            raise StorageError("database does not exist", path=str(target))
        _prepare_parent(target)
    try:
        connection = sqlite3.connect(
            str(target), isolation_level=None, timeout=_BUSY_TIMEOUT_MS / 1000
        )
    except sqlite3.Error as exc:
        raise StorageError("cannot open the database", path=str(target), reason=str(exc)) from exc
    connection.row_factory = sqlite3.Row
    _secure_file(target)
    for pragma in (
        "PRAGMA foreign_keys = ON",
        "PRAGMA journal_mode = WAL",
        "PRAGMA synchronous = NORMAL",
        f"PRAGMA busy_timeout = {_BUSY_TIMEOUT_MS}",
    ):
        connection.execute(pragma)
    return connection


def _prepare_parent(target: Path) -> None:
    """Create the directory when missing and tighten it only when we made it.

    A directory that already exists belongs to whoever created it: it may be a
    shared mount, a system temporary directory, or a folder an operator manages
    on purpose. Tightening it is theirs to decide, so a refused ``chmod`` there
    is not a failure of this tool.
    """
    parent = target.parent
    if parent.exists():
        return
    try:
        parent.mkdir(parents=True, exist_ok=True)
        os.chmod(parent, _DIR_MODE)
    except OSError as exc:
        raise StorageError(
            "cannot create the database directory", path=str(parent), reason=str(exc)
        ) from exc


def _secure_file(target: Path) -> None:
    """Restrict the database file to its owner, whoever created it.

    The file holds berth, owner and payment records, so a database readable by
    other accounts on the machine is refused rather than used.
    """
    if not target.exists():
        return
    try:
        os.chmod(target, _FILE_MODE)
    except OSError as exc:
        raise StorageError(
            "cannot restrict the database file mode", path=str(target), reason=str(exc)
        ) from exc


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run the block in one write transaction, joining an open one if present."""
    if connection.in_transaction:
        yield connection
        return
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")


def close(connection: sqlite3.Connection) -> None:
    try:
        connection.close()
    except sqlite3.Error as exc:  # pragma: no cover - close rarely fails
        raise StorageError("cannot close the database", reason=str(exc)) from exc
