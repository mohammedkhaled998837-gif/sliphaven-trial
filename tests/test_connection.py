"""The database opens with the pragmas and the file mode Sliphaven relies on."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from sliphaven.errors import StorageError
from sliphaven.store.connection import close, connect, transaction


def test_connect_creates_the_file_with_owner_only_mode(tmp_path: Path) -> None:
    db = tmp_path / "nested" / "marina.db"
    connection = connect(db)
    try:
        assert db.exists()
        assert oct(db.stat().st_mode & 0o777) == "0o600"
        assert oct(db.parent.stat().st_mode & 0o777) == "0o700"
    finally:
        close(connection)


def test_pragmas_are_set(tmp_path: Path) -> None:
    connection = connect(tmp_path / "m.db")
    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    finally:
        close(connection)


def test_rows_come_back_by_name(tmp_path: Path) -> None:
    connection = connect(tmp_path / "m.db")
    try:
        connection.execute("CREATE TABLE t (a INTEGER)")
        connection.execute("INSERT INTO t (a) VALUES (5)")
        row = connection.execute("SELECT a FROM t").fetchone()
        assert row["a"] == 5
    finally:
        close(connection)


def test_transaction_rolls_back_on_error(tmp_path: Path) -> None:
    connection = connect(tmp_path / "m.db")
    try:
        connection.execute("CREATE TABLE t (a INTEGER)")
        with pytest.raises(RuntimeError), transaction(connection):
            connection.execute("INSERT INTO t (a) VALUES (1)")
            raise RuntimeError("boom")
        assert connection.execute("SELECT count(*) FROM t").fetchone()[0] == 0
    finally:
        close(connection)


def test_nested_transaction_joins_the_outer_one(tmp_path: Path) -> None:
    connection = connect(tmp_path / "m.db")
    try:
        connection.execute("CREATE TABLE t (a INTEGER)")
        with transaction(connection):
            connection.execute("INSERT INTO t (a) VALUES (1)")
            with transaction(connection):
                connection.execute("INSERT INTO t (a) VALUES (2)")
            assert connection.in_transaction
        assert connection.execute("SELECT count(*) FROM t").fetchone()[0] == 2
    finally:
        close(connection)


def test_foreign_keys_are_enforced(tmp_path: Path) -> None:
    connection = connect(tmp_path / "m.db")
    try:
        connection.execute("CREATE TABLE parent (id TEXT PRIMARY KEY)")
        connection.execute(
            "CREATE TABLE child (id TEXT PRIMARY KEY, parent_id TEXT NOT NULL "
            "REFERENCES parent(id))"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO child (id, parent_id) VALUES ('c', 'missing')")
    finally:
        close(connection)


def test_missing_database_is_an_error_when_not_creating(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        connect(tmp_path / "absent.db", create=False)


def test_connect_rejects_a_non_path() -> None:
    with pytest.raises(StorageError):
        connect("marina.db")  # type: ignore[arg-type]


def test_file_mode_is_restricted_even_for_an_existing_file(tmp_path: Path) -> None:
    db = tmp_path / "wide.db"
    db.write_text("")
    os.chmod(db, 0o644)
    connection = connect(db)
    try:
        assert oct(db.stat().st_mode & 0o777) == "0o600"
    finally:
        close(connection)


def test_a_directory_that_already_exists_is_left_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shared or system directory is not ours to tighten.

    Tightening a directory this tool created is right; refusing to open a
    database because ``chmod`` on someone else's directory is denied is not.
    """
    shared = tmp_path / "shared"
    shared.mkdir()

    real_chmod = os.chmod

    def refuse_on_directories(path: Path, mode: int) -> None:
        if Path(path).is_dir():
            raise PermissionError(1, "Operation not permitted", str(path))
        real_chmod(path, mode)

    monkeypatch.setattr(os, "chmod", refuse_on_directories)
    connection = connect(shared / "marina.db")
    try:
        assert connection.execute("SELECT 1").fetchone()[0] == 1
    finally:
        connection.close()
