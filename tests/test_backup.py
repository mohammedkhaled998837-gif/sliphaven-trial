"""A copy of the book that is worth keeping.

A SQLite file copied while the tool is running is a file that may be half-written. The backup has to
be a consistent snapshot, open on its own, carry the schema it claims and refuse to overwrite.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sliphaven.domain.backup import take_backup
from sliphaven.errors import StorageError


def test_a_backup_opens_on_its_own_and_counts_what_is_in_it(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    found = take_backup(connection, tmp_path / "book.db")
    assert found.path.exists()
    assert found.bytes > 0
    assert found.schema_version > 0
    assert set(found.rows) == {"owners", "vessels", "contracts", "stays", "invoices", "payments"}
    assert found.total_rows == sum(found.rows.values())


def test_the_copy_carries_the_same_schema_as_the_book(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    found = take_backup(connection, tmp_path / "book.db")
    copy = sqlite3.connect(found.path)
    try:
        version = copy.execute("SELECT max(version) FROM schema_migrations").fetchone()[0]
    finally:
        copy.close()
    assert version == found.schema_version


def test_a_backup_will_not_overwrite_a_file(connection: sqlite3.Connection, tmp_path: Path) -> None:
    target = tmp_path / "book.db"
    target.write_text("something somebody meant to keep")
    with pytest.raises(StorageError):
        take_backup(connection, target)
    assert target.read_text() == "something somebody meant to keep"


def test_the_directory_is_made_when_it_is_missing(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    found = take_backup(connection, tmp_path / "not" / "there" / "book.db")
    assert found.path.exists()


def test_the_command_writes_a_backup(cli_yard: dict[str, object], tmp_path: Path) -> None:
    from tests.cli_runner import invoke_json

    target = tmp_path / "book.db"
    payload = invoke_json(["marina", "backup", str(target)], db=cli_yard["db"])[1]
    assert payload["schema_version"] > 0
    assert payload["bytes"] > 0
    assert payload["total_rows"] == sum(payload["rows"].values())
    assert target.exists()
