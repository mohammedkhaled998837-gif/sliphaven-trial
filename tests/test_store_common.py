"""The shared write helpers refuse anything outside the declared columns."""

from __future__ import annotations

import sqlite3

import pytest

from sliphaven.errors import ValidationError
from sliphaven.store.repositories.common import (
    TABLE_COLUMNS,
    bound_list,
    escape_like,
    insert_row,
    require_actor,
    update_row,
)


def test_insert_and_update_round_trip(connection: sqlite3.Connection) -> None:
    insert_row(
        connection,
        "marinas",
        {
            "id": "mrn_1",
            "name": "Harbour Point",
            "currency": "USD",
            "created_at": "2026-05-01T00:00:00+00:00",
        },
    )
    update_row(connection, "marinas", key={"id": "mrn_1"}, values={"name": "Harbour Gate"})
    row = connection.execute("SELECT name FROM marinas WHERE id = 'mrn_1'").fetchone()
    assert row["name"] == "Harbour Gate"


def test_an_unknown_table_is_refused(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        insert_row(connection, "sqlite_master", {"id": "x"})


def test_an_unknown_column_is_refused(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        insert_row(connection, "marinas", {"id": "mrn_1", "password": "hunter2"})


def test_an_empty_update_is_refused(connection: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError):
        update_row(connection, "marinas", key={"id": "mrn_1"}, values={})
    with pytest.raises(ValidationError):
        update_row(connection, "marinas", key={}, values={"name": "x"})


def test_every_declared_table_exists_in_the_schema(connection: sqlite3.Connection) -> None:
    tables = {
        row["name"]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert set(TABLE_COLUMNS) <= tables


def test_declared_columns_match_the_schema(connection: sqlite3.Connection) -> None:
    for table, columns in TABLE_COLUMNS.items():
        actual = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
        assert columns <= actual, f"{table} declares columns it does not have"


def test_bound_list_and_escaping() -> None:
    assert bound_list(["a", "b"]) == '["a", "b"]'
    with pytest.raises(ValidationError):
        bound_list([])
    assert escape_like("50%_off") == "50\\%\\_off"


def test_actor_must_be_present() -> None:
    assert require_actor("  ops ") == "ops"
    with pytest.raises(ValidationError):
        require_actor("   ")
